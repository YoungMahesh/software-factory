# Device Sign-in browser verification

The repeatable check in `dashboard/apps/web/scripts/verify-device-sign-ins.mjs` runs the actual Next.js dashboard with isolated synthetic Basic Auth and intercepted API responses. It starts its own Chromium and dashboard processes, allocates a local port, restores generated Next type declarations, and cleans up on completion. It requires an installed Chromium executable and does not use real Connect or OpenAI credentials.

```bash
pnpm --dir dashboard/apps/web exec node scripts/verify-device-sign-ins.mjs --browser /path/to/chromium --screenshots /path/to/output
```

The browser run passed explicit discovery/re-enrollment, enrollment without implicit login, approval-state removal, login and bound callback submission, instance-pinned replacement confirmation, cancellation, explicit sign-out, action-error retention across successful polls, offline/manual-instance removal, and explicit retry of an interrupted attempt. The Modal pool and other host APIs deliberately return errors to verify that Device Sign-ins remains usable independently. Desktop and mobile checks use viewport widths 1280 and 390 and assert that the section does not overflow.

## Captured states

All host names, account addresses, approval codes, and authorization links below are synthetic. The screenshots show the actual dashboard, not a mock page.

| State | Desktop | Mobile |
| :--- | :--- | :--- |
| Host discovery | [Desktop](../assets/device-sign-ins/discovery-desktop.png) | [Mobile](../assets/device-sign-ins/discovery-mobile.png) |
| Device approval | [Desktop](../assets/device-sign-ins/approval-desktop.png) | [Mobile](../assets/device-sign-ins/approval-mobile.png) |
| Login and callback | [Desktop](../assets/device-sign-ins/login-desktop.png) | [Mobile](../assets/device-sign-ins/login-mobile.png) |
| Replacement confirmation | [Desktop](../assets/device-sign-ins/replacement-desktop.png) | [Mobile](../assets/device-sign-ins/replacement-mobile.png) |
| Sign-out confirmation | [Desktop](../assets/device-sign-ins/signout-desktop.png) | [Mobile](../assets/device-sign-ins/signout-mobile.png) |
| Removal confirmation | [Desktop](../assets/device-sign-ins/removal-confirmation-desktop.png) | [Mobile](../assets/device-sign-ins/removal-confirmation-mobile.png) |
| Removed / revocation unverified | [Desktop](../assets/device-sign-ins/removed-desktop.png) | [Mobile](../assets/device-sign-ins/removed-mobile.png) |
| Offline host | [Desktop](../assets/device-sign-ins/offline-desktop.png) | [Mobile](../assets/device-sign-ins/offline-mobile.png) |
| Unsupported manual instance | [Desktop](../assets/device-sign-ins/manual-desktop.png) | [Mobile](../assets/device-sign-ins/manual-mobile.png) |

## Evidence limits

This establishes browser behavior against the HTTP contract; it does not establish real relay discovery, host approval, or OpenAI OAuth success. Transport and backend checks provide separate evidence. An authorized live device Sign-in remains a distinct verification step.
