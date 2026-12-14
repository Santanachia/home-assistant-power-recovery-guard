# Power Recovery Guard

<img src="custom_components/power_recovery_guard/brand/icon.png" alt="Power Recovery Guard" width="128">

A Home Assistant custom integration that prevents lights from unexpectedly
turning on after a power recovery. It combines UPS state monitoring with
per-device power recovery policies.

## Features

- Select individual lights, devices, areas, floors, or labels.
- Supports raw NUT UPS states such as `OB` and `OL`, and readable states such
  as `On battery` and `Online`.
- Expands light groups to their physical member devices.
- Adds `Management` and `Power-on behavior` controls directly to each source
  device.
- Automatically skips devices that expose a native Power-on behavior option.
- Supports `Off`, `On`, and `Previous state` recovery policies.
- Persists the pre-outage light state across Home Assistant restarts.
- Allows a configurable delay after the UPS returns to mains power.

## Requirements

- Home Assistant 2026.12 or newer.
- A UPS status entity, for example from the NUT integration.
- Lights discoverable in Home Assistant.

## Installation

The integration can be installed from a custom HACS repository:

1. Open **Settings > Marketplace** in Home Assistant.
2. Open the three-dot menu and select **Custom repositories**.
3. Add `https://github.com/Santanachia/home-assistant-power-recovery-guard`.
4. Select **Integration** and install it.
5. Restart Home Assistant.

## Configuration

Open **Settings > Devices & services > Add integration** and select
**Power Recovery Guard**.

Choose:

- the UPS status entity;
- the protected lights, devices, areas, floors, or labels;
- the default recovery behavior;
- the delay after mains power returns.

Only one Power Recovery Guard configuration entry is allowed.

## Per-device controls

Open a protected light's device page. The integration adds:

- **Management**
  - `Automatic`: skip the light if it has a native Power-on behavior setting.
  - `Manage this light`: always apply the selected policy.
  - `Ignore this light`: never modify this light.
- **Power-on behavior**
  - `Off`
  - `On`
  - `Previous state`

For `Previous state`, brightness and supported color attributes are restored
when the light was on before the outage.

## How outage detection works

Power Recovery Guard watches the configured UPS status entity. When it changes
from online to battery power, the current state of every protected light is
persisted. When the UPS returns online, the configured recovery policy is
applied after the recovery delay.

The integration also handles lights that return from `unavailable` or `unknown`
directly in the `on` state.

## Marketplace publication

This repository follows the HACS custom integration layout and includes the
required manifest and local brand assets. It is ready to be submitted to the
Home Assistant Marketplace default repository after testing and a public
release.

## License

[MIT](LICENSE)
