# AI-IDS

## Platform
Web dashboard, Thai first, responsive desktop and mobile. Existing FastAPI backend and vanilla JavaScript frontend.

## Users and purpose
Homeowners reviewing an intrusion notification need to understand monitoring state, inspect evidence, and safely control their alarm. Members and demo viewers have different permissions. The current product is a prototype with simulated cameras and devices; simulated data must remain clearly labeled.

## Confirmed constraints
- User confirmed a clean, easy-to-use light green interface on 12 October 2026. Keep the existing dark option.
- Preserve existing API integrations, PIN confirmation, roles, navigation, camera/zone editing and demo scenes.
- Keep unknown, offline, partially monitored and disarmed states distinct from healthy monitoring.
- Real live video, hardware acknowledgement and actual notification delivery must not be implied by UI-only changes.
- The demo tag `demo-14oct` remains unchanged. UI changes live on a separate branch.

## This pass
Improve the existing visual system and dashboard composition, mobile navigation, readability and source labels. No backend policy changes or migration to another frontend framework.
