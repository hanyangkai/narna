# Visual QA

Local app: frontend `http://127.0.0.1:5210`, API `http://127.0.0.1:8064`. Screenshots were captured with Playwright and reviewed.

Viewports checked: 1920x1080, 1440x900, 1366x768, 1024x768, 768x1024, 390x844, 375x812.

Screens reviewed:

- Company directory
- Company overview, including department status after scrolling the company panel
- AI CEO with the command chat still on the page
- Organization
- Tasks
- Connections
- Settings after save
- Mobile directory and company overview

Findings fixed during QA:

- Company chat no longer covers the dashboard. The composer stays pinned, and the company panel scrolls.
- Company navigation wraps instead of clipping Settings.
- A blocked CEO run is labeled Blocked. Open tasks count only `open` and `active`.
- Without a live model, sending a company chat shows that the CEO cannot execute the request.

The local QA account has no live model, so a successful CEO execution was not available to screenshot.
