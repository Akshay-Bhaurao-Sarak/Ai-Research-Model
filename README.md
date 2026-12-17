# Hirvagaar

Hirvagaar combines a Node.js nursery shop, MongoDB catalog and customer accounts, and a Python plant library. All pages run on one Express server.

## Run locally

Install Node.js 22.9 or newer, Python 3 and MongoDB. Start MongoDB and run `npm ci` once after installing or updating the dependencies. Keep your existing `.env` file. For a new installation, use `.env.example` as a template.

Run the whole application with one command from the project directory. This starts the Express shop and its local Python AI worker together. AI Plant Search at `/ai-model-search` is the assistant interface: its existing search box sends questions to the local model and shows answers, plant records and matching shop product details. The Python worker listens only on loopback port 8081; the shop proxies its API calls. Set `HIRVAGAAR_AI_DIR` in `.env` only if the AI worker is stored in a different folder.

```sh
npm start
```

Open the [welcome screen](http://localhost:8000/), [home page](http://localhost:8000/home), [shop](http://localhost:8000/listings) or [plant library](http://localhost:8000/ai-model-search). The shell's PORT setting overrides `.env`. The default port is 8000.

The default database is `mongodb://127.0.0.1:27017/hirvagaar`. Use a dedicated Hirvagaar database for MONGODB_URI. Startup inserts missing plants from `init/data.js` using a stable source ID. This preserves existing listings, prices and edits. Retired listings stay hidden after a restart. The same import can be run manually with `npm run seed`.

## Shopping and accounts

The bag stays in browser storage. Guests can check out with a name and phone number. Customers can create an account to keep addresses, manage a temporary delivery location, view their orders, track status, reorder or contact the store. Payment reminders store only the last four digits. The newsletter form is still a demo.

Pickup is free where offered. Delivery costs ₹80 once per order, waived for a subtotal above ₹999. The shop adds no separate tax line. Confirm your price and shipping policy before taking live orders. Phone numbers, stock and delivery estimates are not independently verified. Staff update fulfillment status manually.

Delivery and signup require a location in India. A search query or map point goes to Photon for location lookup. Set PHOTON_URL to use a different Photon server. The map uses Leaflet and OpenStreetMap with optional Google Maps integration. Only use a browser-restricted key for HIRVAGAAR_GOOGLE_MAPS_BROWSER_KEY.

## Store staff

Local development permits catalog changes from loopback when no Razorpay key ID is set. Configuring a payment key ID or setting NODE_ENV=production restricts catalog changes to staff and admins. The store dashboard always requires staff or admin access. Use HTTPS with NODE_ENV=production for a public deployment.

For first-time staff setup, sign up in Hirvagaar, verify the account belongs to the intended operator, and use the MongoDB shell connected to the Hirvagaar database. Replace the example email with that account's lowercase email.

```js
db.accounts.updateOne({ email: "operator@example.com" }, { $set: { role: "staff" } })
```

Reload and open [Store Dashboard](http://localhost:8000/account/staff) to manage orders and reports.

## Razorpay

Cash on delivery and pay at store create actual local orders. Online payment is disabled until both API keys are configured. Start with a separate pair of Hirvagaar test keys. Add the following names to your private `.env` file and restart the app. Never put private keys in a template, browser script or chat.

- `HIRVAGAAR_RAZORPAY_KEY_ID` identifies the checkout account.
- `HIRVAGAAR_RAZORPAY_KEY_SECRET` is used only by the server.
- `HIRVAGAAR_RAZORPAY_WEBHOOK_SECRET` must match the separate signing secret configured for the webhook.

For [Razorpay Standard Checkout](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps/), configure payment capture in the matching account and mode. Register the public HTTPS endpoint `/api/webhooks/razorpay` for `payment.captured`. Razorpay cannot deliver webhooks to localhost. Follow the [webhook testing guide](https://razorpay.com/docs/webhooks/validate-test/) before enabling live keys.

Checkout checks each price in MongoDB and creates an INR order in paise. An online order stays pending until a verified checkout callback with a captured payment or a signed capture webhook matches that order and amount. Check pending or interrupted transactions in the dashboard before retrying. No payment credentials are supplied.

## AI Plant Search

AI Plant Search is the single user interface for the local Qwen assistant. Its existing search field submits questions to the assistant worker, which uses the persistent Hot/Warm/Cold memory and the shared botanical CSV. Answers show matching records and link to active MongoDB product pages when a catalog match exists. Local Ollama must be running with `qwen3:8b` installed for generated answers. The assistant worker is an API service; it does not expose a separate web page.

For optional data refreshes, install requests, psutil and pandas, set PERENUAL_API_KEY in the shell and run `npm run plants:fetch` followed by `npm run plants:enrich`. Keep the SQLite checkpoint with the bulk CSV. Fertilizer profiles are unverified estimates from keyword rules.

## Local AI worker

`npm start` launches the Express shop and Python AI worker together. The worker
stays on loopback port 8081; the shop proxies its API calls from AI Plant Search.
The worker code and enriched CSV now live in this project folder alongside the shop.
The worker reads the same `ultimate_plant_data.csv` used by the shop.

## Tests

Run `npm test` with a local MongoDB server. The tests use temporary databases on 127.0.0.1 and simulated payment and location responses. HIRVAGAAR_TEST_PORT can override the default MongoDB test port of 27017. Run `python3 -m unittest` in the environment with data collection dependencies to test bulk processing.
