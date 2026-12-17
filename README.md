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
- Adds a `Power-on behavior` control directly to each light device that does
  not already expose an enabled native Power-on behavior option.
- Supports `Default`, `Off`, `On`, `Previous state`, and `Ignore` per device.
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

Devices that already expose an enabled native `Power-on behavior` entity are
skipped automatically and receive no duplicate entities. If a device's native
setting does not work reliably in firmware, disable its native `select` entity
in Home Assistant and Power Recovery Guard will take over automatically.

For every other protected light device, open its device page to configure
**Power-on behavior**:

- `Default`: use the integration's configured default behavior
- `Off`: turn the light off after recovery
- `On`: turn the light on after recovery
- `Previous state`: restore the pre-outage state
- `Ignore`: never modify this light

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
