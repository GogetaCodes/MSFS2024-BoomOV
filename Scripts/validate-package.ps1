[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$errors = [System.Collections.Generic.List[string]]::new()
$warnings = [System.Collections.Generic.List[string]]::new()

function Test-RequiredFile {
    param([string]$RelativePath)
    $path = Join-Path $root $RelativePath
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        $errors.Add("Missing required file: $RelativePath")
    }
}

function Get-IniValue {
    param(
        [string]$Path,
        [string]$Key
    )

    $match = Select-String -LiteralPath $Path -Pattern "^\s*$([regex]::Escape($Key))\s*=\s*(.*)$"
    if (-not $match) {
        $relativePath = $Path.Substring($root.Length).TrimStart('\')
        $errors.Add("Missing CFG key '$Key' in $relativePath.")
        return $null
    }

    $value = ($match.Matches[0].Groups[1].Value).Split(';', 2)[0].Trim()
    return $value.Trim('"')
}

$requiredFiles = @(
    'BoomOvertureProject.xml',
    'PackageDefinitions\boom-overture.xml',
    'PackageSources\boom-overture\SimObjects\Airplanes\boom-overture\aircraft.cfg',
    'PackageSources\boom-overture\SimObjects\Airplanes\boom-overture\flight_model.cfg',
    'PackageSources\boom-overture\SimObjects\Airplanes\boom-overture\engines.cfg',
    'PackageSources\boom-overture\SimObjects\Airplanes\boom-overture\systems.cfg',
    'PackageSources\boom-overture\SimObjects\Airplanes\boom-overture\cameras.cfg',
    'Data\aircraft-profile.json',
    'Data\sources.md'
)

foreach ($file in $requiredFiles) {
    Test-RequiredFile -RelativePath $file
}

try {
    $project = [xml](Get-Content -LiteralPath (Join-Path $root 'BoomOvertureProject.xml') -Raw)
    $package = [xml](Get-Content -LiteralPath (Join-Path $root 'PackageDefinitions\boom-overture.xml') -Raw)
    if ($project.DocumentElement.LocalName -ne 'Project') {
        $errors.Add("BoomOvertureProject.xml root must be <Project> (found <$($project.DocumentElement.LocalName)>).")
    }
    if ($package.DocumentElement.LocalName -ne 'AssetPackage') {
        $errors.Add("Package definition root must be <AssetPackage> (found <$($package.DocumentElement.LocalName)>).")
    }
    elseif (-not $package.AssetPackage.PackageOrderHint) {
        $errors.Add('Package definition needs a <PackageOrderHint> (CUSTOM_SIMOBJECTS for this aircraft); MSFS 2024 fails validation without it.')
    }
}
catch {
    $errors.Add("Project XML is not well-formed: $($_.Exception.Message)")
}

$profilePath = Join-Path $root 'Data\aircraft-profile.json'
if (Test-Path -LiteralPath $profilePath) {
    try {
        $profile = Get-Content -LiteralPath $profilePath -Raw | ConvertFrom-Json
        $requiredTargets = @(
            'passenger_capacity',
            'cruise_speed_mach',
            'design_range_nmi',
            'service_ceiling_ft',
            'engine_count',
            'length_ft',
            'wingspan_ft',
            'height_ft',
            'maximum_takeoff_weight_lb',
            'fuel_capacity_gal',
            'static_thrust_per_engine_lbf'
        )

        foreach ($target in $requiredTargets) {
            if (-not $profile.targets.PSObject.Properties.Name.Contains($target)) {
                $errors.Add("Aircraft profile is missing target: $target")
                continue
            }

            $record = $profile.targets.$target
            if ($record.status -notin @('public', 'estimated', 'creative', 'simulator_tested')) {
                $errors.Add("Target '$target' has invalid status '$($record.status)'.")
            }
            if (-not $record.source_id) {
                $errors.Add("Target '$target' has no source_id.")
            }
        }

        $flightModelPath = Join-Path $root 'PackageSources\boom-overture\SimObjects\Airplanes\boom-overture\flight_model.cfg'
        $enginePath = Join-Path $root 'PackageSources\boom-overture\SimObjects\Airplanes\boom-overture\engines.cfg'
        $cfgChecks = @(
            @{ Path = $flightModelPath; Key = 'max_gross_weight'; Expected = $profile.targets.maximum_takeoff_weight_lb.value },
            @{ Path = $flightModelPath; Key = 'empty_weight'; Expected = $profile.targets.empty_weight_lb.value },
            @{ Path = $flightModelPath; Key = 'wing_span'; Expected = $profile.targets.wingspan_ft.value },
            @{ Path = $flightModelPath; Key = 'fuselage_length'; Expected = $profile.targets.length_ft.value },
            @{ Path = $enginePath; Key = 'static_thrust'; Expected = $profile.targets.static_thrust_per_engine_lbf.value }
        )

        foreach ($check in $cfgChecks) {
            if (-not (Test-Path -LiteralPath $check.Path)) {
                continue
            }

            $actual = Get-IniValue -Path $check.Path -Key $check.Key
            if ($null -ne $actual -and [double]$actual -ne [double]$check.Expected) {
                $errors.Add("CFG value '$($check.Key)' is $actual but aircraft-profile.json defines $($check.Expected).")
            }
        }

        # MSFS 2024 has no fuel_capacity key; total the tank capacities (4th field of each tank line).
        if (Test-Path -LiteralPath $flightModelPath) {
            $tankTotal = 0.0
            foreach ($tank in 'LeftMain', 'RightMain', 'Center1') {
                $value = Get-IniValue -Path $flightModelPath -Key $tank
                if ($null -ne $value) { $tankTotal += [double]($value.Split(',')[3].Trim()) }
            }
            if ($tankTotal -ne [double]$profile.targets.fuel_capacity_gal.value) {
                $errors.Add("Fuel tanks total $tankTotal gal but aircraft-profile.json defines $($profile.targets.fuel_capacity_gal.value).")
            }
        }
    }
    catch {
        $errors.Add("Aircraft profile JSON is invalid: $($_.Exception.Message)")
    }
}

$modelRoot = Join-Path $root 'PackageSources\boom-overture\SimObjects\Airplanes\boom-overture\model'
$gltfFiles = @(Get-ChildItem -LiteralPath $modelRoot -Filter '*.gltf' -Recurse -File -ErrorAction SilentlyContinue)
if ($gltfFiles.Count -eq 0) {
    $warnings.Add('No glTF model is present. The package is a source skeleton and cannot yet be flight-tested.')
}

if ($warnings.Count -gt 0) {
    Write-Host 'Warnings:' -ForegroundColor Yellow
    $warnings | ForEach-Object { Write-Host "  - $_" -ForegroundColor Yellow }
}

$blenderScripts = @(
    'Tools\blender\build_airframe.py',
    'Tools\blender\build_animations.py',
    'Tools\blender\build_textures.py',
    'Tools\blender\build_cockpit.py',
    'Tools\blender\export_package.py',
    'Tools\blender\run_pipeline.py',
    'Tools\blender\verify_gear_motion.py'
)
foreach ($file in $blenderScripts) {
    Test-RequiredFile -RelativePath $file
}

if ($errors.Count -gt 0) {
    Write-Host 'Validation failed:' -ForegroundColor Red
    $errors | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
    exit 1
}

Write-Host "Validation passed with $($warnings.Count) warning(s)." -ForegroundColor Green
