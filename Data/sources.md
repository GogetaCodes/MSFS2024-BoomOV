# Aircraft data provenance

## Public-source anchors

- `boom-overture-overview`: [Boom Supersonic — Overture](https://boomsupersonic.com/overture)
  - The 2022 refined-aircraft announcement is archived at
    [Refined Overture announcement](https://boomsupersonic.com/press-release/refined-overture-northrop-grumman).
  - Used for the 65-80 seat cabin, Mach 1.7 cruise over water, Mach 0.94
    subsonic cruise, 4,250 nmi range, four wing-mounted engines, and exterior
    dimensions of 201 ft long, 106 ft wide, and 36 ft high.
  - These values are product goals and should not automatically be treated as
    certified aircraft limits.
- `boom-symphony-reveal`: [Boom Supersonic — Symphony](https://boomsupersonic.com/symphony)
  - Used for the four-engine medium-bypass turbofan architecture.

## Engineering estimates

Estimated records are deliberately stored separately in
`aircraft-profile.json`. They are not claims about the unpublished Overture
design.

| Source ID | Initial rationale |
| --- | --- |
| internal-estimate-003 | Starting MTOW chosen to support four estimated 35,000 lbf engines and fuel. |
| internal-estimate-004 | Starting empty-mass fraction of approximately 52% of MTOW. |
| internal-estimate-005 | Fuel volume starting point for a transoceanic mission; refine with mission tests. |
| internal-estimate-006 | Initial installed-thrust assumption to produce a near 0.58 thrust/weight ratio. |

## Creative decisions

Creative values exist to make the aircraft testable. They must remain tagged
as creative until supported by public evidence or a validated simulator goal.
For `creative-limit-001`, Mach 1.75 is a temporary overspeed margin rather
than a claimed Overture operating limit.

## Reference-media policy

Boom's [Overture media assets](https://boomsupersonic.com/media-assets/overture)
provide useful visual reference material, but public availability does not
automatically grant redistribution rights for an add-on. Use official media
as modeling reference only, obtain separate permission before including it,
and create all geometry and textures independently.

FlyByWire A380 quality is a benchmark for depth, consistency, usability, and
MSFS integration. Its models, textures, systems code, and other package assets
must not be copied or redistributed into this project.

Third-party MSFS packages may be inspected as private technical and visual
references. This does not grant permission to redistribute or derive distributed
assets from them. Keep those packages outside the repository, rebuild geometry,
textures, sounds, avionics, and systems independently, and retain only
non-asset audit metrics such as object counts, dimensions, feature categories,
and animation coverage. Direct asset reuse requires separate written permission
recorded in `THIRD_PARTY_NOTICES.md` before it enters this repository.

The `Scripts\audit-reference-models.py` tool implements that clean-room audit:

```powershell
python .\Scripts\audit-reference-models.py `
  --reference "C:\path\to\external-aircraft-package" `
  --output ".\reference-audit.json"
```

## Change process

1. Add or update the canonical value in `aircraft-profile.json`.
2. Add the source or rationale here.
3. Update dependent CFG values.
4. Run `Scripts\validate-package.ps1`.
5. Record MSFS version, weather, weight, and route for every measured result.
