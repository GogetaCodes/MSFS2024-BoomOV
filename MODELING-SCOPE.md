# High-detail aircraft modeling scope

## Quality target

The aircraft will be built to a high-detail community standard, using the
FlyByWire A380 as a benchmark for model completeness, systems integration,
interaction depth, performance, and presentation. The benchmark is a quality
goal, not permission to reuse FBW assets or implementation code.

All meshes, textures, sounds, source code, and cockpit instruments in this
project must be original or independently licensed. Public Boom imagery is
reference material and is not copied into the distributed package unless its
license explicitly permits that use.

## Public geometry baseline

Create the master exterior around Boom's published 2022 Overture dimensions:

| Element | Target |
| --- | --- |
| Length | 201 ft / 61.26 m |
| Wingspan | 106 ft / 32.31 m |
| Height | 36 ft / 10.97 m |
| Engines | Four wing-mounted turbofans |
| Passenger cabin | 65-80 seats |

The public dimensions define the aircraft envelope. Fuselage cross sections,
planform curves, landing gear geometry, door locations, cockpit dimensions,
and internal systems remain engineering interpretations until authoritative
data is available.

## Exterior deliverables

- Clean, quad-oriented master mesh with believable panel flow
- Accurately proportioned nose, canopy, wing, gull area, and tail
- Four independently detailed nacelles, fans, exhausts, and reverser areas
- 4K exterior albedo/PBR coverage, engine inlet/interior detail, reversible
  bypass cascades, stators, spinners, exhaust petals, and attachment effects
- Fuselage panel lines, service panels, inspection panels, antennas, and probes
- Separate doors, cargo doors, gear doors, spoilers, slats/flaps if visible,
  ailerons, elevators, and rudder
- Tricycle landing gear with compression, steering, bogie articulation, and
  wheel detail, including original hydraulic cylinders, hoses, fittings,
  brake packs, hubs, sidewalls, tread, and tire compression geometry
- Exterior and interior-visible passenger windows
- Navigation, beacon, strobe, landing, taxi, runway-turnoff, and logo lights
- Contrails, heat/shimmer, engine, rain, icing, and tire effects where supported
- Consistent MSFS node names for animations, cameras, lights, and effects
- LOD0 through at least LOD3, plus an external display variant if performance
  requires it

## Cockpit and cabin deliverables

- Independently designed original cockpit inspired by published Overture
  flight-deck renders
- Fully modeled captain, first officer, pedestal, overhead, glareshield,
  sidewalls, seats, windows, and structural details
- Interactive displays and controls with mouse and controller support
- Native MSFS instrument framework with WASM-backed custom systems where needed
- Functional exterior-view and cabin cameras
- Original forward taxi-vision camera and cockpit display feed to preserve
  runway and taxi visibility without a droop nose; framing and availability
  rules require simulator tuning
- At least one complete 65-80 passenger cabin configuration
- Cabin lighting, seatbelt/no-smoking indications, doors, and emergency exits
- Accessibility-conscious readable text, contrast, and non-color-only states

## Materials and textures

- MSFS 2024 PBR material workflow
- UVs suitable for livery painting without baking text into primary textures
- Shared texture atlases where they reduce draw calls without harming livery
  usability
- Separate normal, roughness, metalness, decals, cabin, cockpit, and lighting
  texture sets
- Original livery template and at least one neutral Boom-inspired concept
  livery
- No official logos or imagery unless distribution permission is verified

## Animation and systems acceptance

The first complete release should target:

- Accurate public cruise-speed, range, ceiling, dimension, and engine-count
  presentation
- Supersonic and subsonic flight-mode behavior with clearly documented estimates
- Flight-control and autopilot operation across the complete flight envelope
- Electrical, fuel, hydraulic, pneumatic, bleed, pressurization, anti-ice, and
  environmental systems with failures or degradation where useful
- EFB, checklists, takeoff/landing performance, and weight/balance workflows
- Pushback, refueling, loading, ground services, and boarding integration
- Functional audio, warning logic, annunciations, and interactive cockpit
- Deterministic checks for key system transitions and parameter provenance

## Production gates

1. **Reference gate:** public geometry and approved visual references catalogued.
2. **Blockout gate:** 201 x 106 x 36 ft silhouette tested in Blender and MSFS.
3. **Exterior gate:** high-detail mesh, UVs, PBR materials, LODs, and animations.
4. **Cockpit gate:** modeled flight deck with complete interactive geometry.
5. **Systems gate:** end-to-end flights with normal, degraded, and failure cases.
6. **Performance gate:** MSFS frame-time and draw-call limits measured on the
   agreed test hardware.
7. **Release gate:** package validation, licensing review, liveries, manual,
   known limitations, and community testing completed.

The 4K exterior is benchmarked against FBW A380-class visual density and
integration depth; that benchmark is not a quality claim and not permission
to reuse any FlyByWire asset. Geometry, textures, mechanisms, effects, and
systems must be original or independently licensed.

Technical audits, texture resolution, object counts, animation counts, valid
glTF export, and LOD presence do not establish visual quality. The exterior
gate additionally requires recorded Blender renders from front three-quarter,
side, and top views, comparison with approved Boom media, and a simulator
review demonstrating that the aircraft does not read as a generic supersonic
blockout, Concorde derivative, or simple procedural loft.

The exterior gate is a hard production dependency: do not begin production
cockpit, cabin, or avionics modeling until the exterior readiness audit passes
and the exterior has been visually reviewed in Blender and MSFS 2024. Prototype
interior assets may exist for interface planning, but they are not production
work and must not change the exterior-first milestone order.

### Exterior milestone — technical/package gate

As of the current build, the exterior technical/package gate has passed:

- 201 x 106 x 36 ft verified airframe envelope
- Original curved fuselage, cranked gull wing, root blend, tail, nacelles,
  pylons, fan, stator, spinner, liner, exhaust, and reverser geometry
- Detailed nose/main gear, four-wheel bogies, brakes, tread, torque links,
  hydraulic rods, fittings, hoses, doors, and verified motion endpoints
- Separate flaps, elevons, rudder, spoilers, slats, passenger/service/cargo
  doors, effects, and light attach nodes
- 4K exterior PBR texture sets and three original liveries
- Exterior LOD0 through LOD3 with passing readiness audit
- MSFS 2024 Package Tool rebuild completed with an empty `_RPTErrors.xml`

This closes only the exterior structural/package milestone. It does not close
the visual-reference or art-direction gate. Cockpit, cabin, avionics, simulator
performance, and flight-model work are active phases, and exterior proportion,
silhouette, materials, engines, gear, and lighting remain subject to continued
live Blender and simulator comparison.

## First sim test checklist

Items set from assumptions in the Blender pipeline that must be confirmed in MSFS:

- Nose points forward (model uses Blender -Y as forward) and the aircraft sits
  on its wheels at the right height (contact points in `flight_model.cfg`).
- Gear: retracts/extends with doors in the right order; nose wheel steers the
  right way; tires roll forward.
- Control surfaces: elevator, aileron and rudder deflect in the correct
  direction (frame 0/100 directions in `build_animations.py` are assumptions);
  flaps go down.
- Engine fans spin; navigation, beacon, strobe, landing and taxi lights appear
  at their nodes.
- Cockpit: camera eye point, windshield transparency, no see-through gaps;
  thrust levers follow the throttles.
- Liveries: all three appear in the aircraft selector with the right colours.

## Scope caveat

A380/FlyByWire parity is a long-term quality benchmark rather than a promise
that one contributor can reproduce it quickly. Exterior model quality can be
built first, but full cockpit, systems, audio, testing, and release work require
substantial specialized effort.
