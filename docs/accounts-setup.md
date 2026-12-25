# Setting up accounts

Sign-in uses Streamlit's `st.login` with Auth0. Auth0 keeps the accounts and shows the sign-in page. The keys go in the app's
secret settings on Streamlit Cloud (the app's menu > Settings > Secrets), never in this repository.

## 1. Auth0

1. Create a tenant in the US region at auth0.com, on the Free plan.
2. Applications > Applications > Create Application > Regular Web Applications. Name it Offherd, because visitors see the name.
3. In its Settings, put both of these lines, separated by a comma, in **Allowed Callback URLs** and again in **Allowed Logout URLs**:
   - `https://automated-investment-screener-acksd3ewrcgscdudeffuy9.streamlit.app/~/+/oauth2callback`
   - `https://automated-investment-screener-acksd3ewrcgscdudeffuy9.streamlit.app/oauth2callback`
4. Copy the Domain, Client ID and Client Secret from the same page.
5. So that visitors can delete their account: in Advanced Settings > Grant Types tick **Client Credentials**. Then Applications >
   APIs > Auth0 Management API > Application Access > Offherd > Edit, grant **Client Access** with `delete:users` and nothing else.

## 2. Google

1. At console.cloud.google.com create a project, then open Google Auth Platform. App name Offherd, audience External,
   authorized domain `auth0.com`. Don't add a logo: with one, Google limits sign-ins until it has reviewed the app.
2. Clients > New Client > Web application. Authorized JavaScript origin `https://YOUR_AUTH0_DOMAIN`, authorized redirect address
   `https://YOUR_AUTH0_DOMAIN/login/callback`.
3. Under Audience, publish the app, so that people other than test users can sign in.
4. In Auth0: Authentication > Social > Google. Paste Google's Client ID and Client Secret, keep only the basic profile, turn it on
   for Offherd, and press Try Connection.

## 3. Apple (optional, needs the paid Apple Developer Program)

1. At developer.apple.com > Certificates, Identifiers & Profiles, register an App ID with Sign in with Apple switched on.
2. Register a Services ID named Offherd. Configure Sign in with Apple with the domain `YOUR_AUTH0_DOMAIN` and the return address
   `https://YOUR_AUTH0_DOMAIN/login/callback`.
3. Keys > new key with Sign in with Apple. Download the file. Apple offers it once.
4. In Auth0: Authentication > Social > Create Connection > Apple. Client ID is the Services ID. Fill in the key file's text, the Key
   ID and the Team ID, and turn it on for Offherd.

## 4. The app's secret settings

Leave out the `[auth.apple]` part until Apple is set up. Each part adds one button.

```toml
[auth]
redirect_uri = "https://automated-investment-screener-acksd3ewrcgscdudeffuy9.streamlit.app/~/+/oauth2callback"
cookie_secret = "PASTE_40_OR_MORE_RANDOM_CHARACTERS"

[auth.email]
client_id = "PASTE_CLIENT_ID"
client_secret = "PASTE_CLIENT_SECRET"
server_metadata_url = "https://YOUR_AUTH0_DOMAIN/.well-known/openid-configuration"
authorize_params = { connection = "Username-Password-Authentication" }

[auth.google]
client_id = "PASTE_CLIENT_ID"
client_secret = "PASTE_CLIENT_SECRET"
server_metadata_url = "https://YOUR_AUTH0_DOMAIN/.well-known/openid-configuration"
authorize_params = { connection = "google-oauth2" }

[auth.apple]
client_id = "PASTE_CLIENT_ID"
client_secret = "PASTE_CLIENT_SECRET"
server_metadata_url = "https://YOUR_AUTH0_DOMAIN/.well-known/openid-configuration"
authorize_params = { connection = "apple" }

[accounts]
contact = "AN_ADDRESS_VISITORS_CAN_WRITE_TO"
lock_pages = false
```

All three use Auth0's keys, not Google's or Apple's. `contact` is shown to everyone on the Privacy page.

Sign up, sign out, sign in and delete an account on the live app with each button. Only then set `lock_pages = true`. Setting it
back to `false` opens every page again at once.

## Limits to know

- Streamlit Community Cloud's terms (November 2025) allow apps that handle personal data only for personal, non-commercial use, bar
  data under stricter protection rules, naming financial information, and ask that keys be replaced at least every 90 days. That is
  why portfolios are not saved to an account, and why the app has to move to other hosting before it charges anyone.
- Auth0's own email sender is meant for testing: ten messages a minute, from no-reply@auth0user.net. An email service of your own
  can be connected later.
- Someone who signs up with Google and later with email has two accounts. Nothing depends on which one is used.
