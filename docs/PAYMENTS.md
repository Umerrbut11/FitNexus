# Payments in FitNexus

FitNexus takes payments in two ways:

1. **Staff record it by hand**: cash at the desk, a bank slip, or money a member sent to the gym's own
   JazzCash / Easypaisa account. `POST /api/v1/transactions/` (owner, manager, front desk; refunds owner/manager).
2. **The member pays online** through **JazzCash** or **Easypaisa** hosted checkout (this document).

Stripe was removed on 2026-11-28. Migration `memberships 0004` switches off any Stripe payment methods that existed.

## Set-up

1. Get **sandbox** credentials from each provider:
   - JazzCash merchant portal: Merchant ID, Password, Integrity Salt.
   - Easypaisa (Easypay) merchant portal: Store ID and the 16-character Hash Key. Also ask Easypaisa for the
     **transaction-status inquiry API** username and password.
2. Put them in `.env` (see `.env.example`). They are read only from the environment, never stored in the database
   or returned by the API.
3. Set `PAYMENT_CALLBACK_BASE_URL` to the public address of the site (e.g. `https://app.fitnexus.com`). The
   gateways send customers back to URLs under it.
4. In the app, the owner adds a payment method of type `jazzcash` and/or `easypaisa` for the gym.

If a gateway's variables are empty, starting a checkout answers **503** and nothing else breaks.

## Flow

```
Member app ──POST /api/v1/gateway/checkout/ {payment_id, payment_method_id}──▶ FitNexus
           ◀── {checkout, redirect: {action_url, method, fields}} ──
Browser   ──auto-submit form──▶ JazzCash / Easypaisa page ──(customer pays)──▶ back to FitNexus
FitNexus  verifies ─▶ records a completed Transaction ─▶ Payment status ─▶ membership activated (if pending)
Browser   ──▶ /payments/result/?ref=<reference>
```

- `POST /api/v1/gateway/checkout/` creates a **GatewayCheckout** row first. It fixes the gym, the payment and the
  **amount** (the outstanding balance) before the customer leaves. Members can pay only their own payments.
- The front end builds a hidden form from `redirect.fields` and submits it to `redirect.action_url`.

### JazzCash ("Page Redirection", v1.1)

- Request and result are signed with **pp_SecureHash** = HMAC-SHA256(key = Integrity Salt,
  message = salt + "&" + all non-empty `pp_*` values sorted by field name). Amount is in paisa.
- `POST /api/v1/gateway/jazzcash/return/` checks the signature, the merchant ID, the reference and the
  amount. Only `pp_ResponseCode = 000` counts as paid; `124` / `157` are pending; others failed.

### Easypaisa (Easypay hosted checkout)

- `merchantHashedReq` = base64(AES-128-ECB(hash key, "amount=..&autoRedirect=..&...&storeId=..")).
- Easypay → `/api/v1/gateway/easypaisa/step1/` (with `auth_token`) → FitNexus forwards to `Confirm.jsf` →
  customer pays → `/api/v1/gateway/easypaisa/return/`.
- That last redirect is **not signed**, so FitNexus never trusts it. It asks Easypay directly (status inquiry
  API). Without inquiry credentials the checkout stays **awaiting verification** and an owner/manager confirms it:
  `POST /api/v1/gateway/checkouts/<id>/verify/` with `{"confirm": true, "note": "<Easypaisa transaction ID>"}`,
  or `{}` to re-run the inquiry.

## Safety rules (all covered by `apps/payments/test_gateways.py`)

- A callback can only say "reference X was paid"; it cannot pick the payment or the amount.
- Wrong or missing signature → ignored. Amount different from the checkout → checkout failed, nothing credited.
- Repeated callbacks credit the money once (row lock + final states never change).
- Another gym's payment method, another member's payment, non-PKR payments, fully paid payments → refused.
- Callback endpoints are rate-limited (`gateway_callback`, 60/min) and checkout start too (`checkout`, 20/min).

## Before going live (must do)

The two signature formats were checked against independent implementations (Node.js / OpenSSL), but **not yet
against the real sandboxes**, because that needs your merchant credentials. With sandbox credentials:

1. Do one successful and one cancelled payment on each gateway; check the Payment and Transaction rows.
2. Easypaisa: confirm the inquiry API URL and response fields with Easypaisa (`EASYPAISA_INQUIRY_URL` can override
   the default path) and adjust `EasypaisaGateway.parse_inquiry` if their answer differs.
3. JazzCash's page-redirection form contains `pp_Password` (their design). Use the transaction password they
   issue for the integration, not a portal login password.

## API summary

| Method | Path | Who |
|---|---|---|
| POST | `/api/v1/gateway/checkout/` | member (own payment) or staff |
| GET | `/api/v1/gateway/checkouts/?payment=<id>` | staff: all; member: own |
| POST | `/api/v1/gateway/checkouts/<id>/verify/` | owner, manager |
| POST | `/api/v1/gateway/jazzcash/return/` | JazzCash (browser) |
| GET/POST | `/api/v1/gateway/easypaisa/step1/` | Easypaisa (browser) |
| GET/POST | `/api/v1/gateway/easypaisa/return/` | Easypaisa (browser) |
| GET | `/payments/result/?ref=<reference>` | anyone with the reference |
