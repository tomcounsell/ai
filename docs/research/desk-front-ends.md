# Front ends for answering Tom's Desk from an iPhone

Read 2026-12-29. Each would call `record_desk_answer` (`core/desk_answer.py`);
only the Slack cards are built (`docs/plans/desk-one-tap.md`).

## Pushcut (not built: it needs a purchase and a public endpoint)

| Question | Answer | Source |
|---|---|---|
| Can a notification action POST to our webhook without opening an app? | Yes. An action takes `url` and `urlBackgroundOptions` (`httpMethod`, `httpHeader`, `httpContentType`, `httpBody`), and several can be sent with each notification. Background requests need Pro. | [Notifications](https://www.pushcut.io/support/notifications), [App Store](https://apps.apple.com/us/app/pushcut-shortcuts-automation/id1450936447) |
| Can a tap on a widget do the same? | No documented way. The API's `onTap` is `openPushcut`, `runShortcut`, `runHomeKitScene` or `openURL`, and the page says a tap opens Pushcut, "required by Apple". | [Widgets](https://www.pushcut.io/support/widgets) |
| How soon does a widget change? | "It may take some minutes"; the page suggests waiting 10 to 15. | [Widgets](https://www.pushcut.io/support/widgets) |
| Which tier, at what price? | Pro, for widgets, background requests and notifications with their own text: $1.99 a month, $17.99 a year, or $39.99 once. Server Extended ($2.49 a month) is not needed. | [Pricing](https://www.pushcut.io/pricing) |

The API takes an `API-Key` header at `https://api.pushcut.io/v1` and is
rate limited; no figures are given
([Integrations](https://www.pushcut.io/support/integrations)). Its reference
page (`/webapi`) could not be read. Whether notification text is stored or
encrypted end to end is not stated, and it would hold client matters.

It also needs a public HTTPS address, which Valor does not have. That would be
Valor's first one: a secret header, a rate limit and known keys only, as Tom
asked. The header's secret would sit inside each notification's action.

## A small native iOS app (estimate only)

An app with one interactive WidgetKit widget: the top item, with Approve, No
and Later as App Intents that call the same endpoint Pushcut would.

- **What it gives that the others do not.** The answer and the next item on
  the Home Screen or Lock Screen, with no chat and no notification to find.
  Slack cannot put a button there, and a Pushcut widget only opens something.
- **Size.** Small: one widget, three intents, a settings screen for the
  address and key (kept in the Keychain), and a "write an answer" screen,
  since a widget has no text field. The work outside the app is larger: the
  public endpoint and its key, Apple push so the widget changes when a new
  item arrives, signing, and a build to TestFlight at least every 90 days.
  Writing it is the short part; most of the elapsed time is Tom's Apple steps
  and trying it on his phone.
- **What it needs from Tom.** An Apple Developer Program membership
  ([$99 a year](https://developer.apple.com/programs/whats-included/)) or a
  seat on an existing one, TestFlight on his phone, and a tap to install each
  build ([a build lasts 90 days](https://developer.apple.com/help/app-store-connect/test-a-beta-version/testflight-overview)).
- **Not checked.** Apple's widget pages could not be read. From general
  knowledge: widget buttons run an intent without opening the app from iOS 17,
  the widget reloads after one, and other reloads are on a daily budget.
- **When.** Only if the Slack cards are in use and opening Slack is still the
  slow part.
