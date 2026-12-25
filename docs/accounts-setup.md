# Setting up accounts

Sign-in uses Streamlit's `st.login` with Auth0. Auth0 keeps the accounts and shows the sign-in page. The keys go in the app's
secret settings on Streamlit Cloud (share.streamlit.io, the three dots beside the app > Settings > Secrets), never in this repository.

## 1. Auth0

1. Create a tenant in the US region at auth0.com, on the Free plan.
2. Applications > Applications > Create Application > Regular Web Applications. Name it Offherd, because visitors see the name.
3. In its URLs tab, put both of these lines, separated by a comma, in **Allowed Callback URLs** and again in **Allowed Logout URLs**:
   - `https://automated-investment-screener-acksd3ewrcgscdudeffuy9.streamlit.app/~/+/oauth2callback`
   - `https://automated-investment-screener-acksd3ewrcgscdudeffuy9.streamlit.app/oauth2callback`
4. Copy the Domain, Client ID and Client Secret from its Settings tab.
5. So that visitors can delete their account, create a second application: Create Application > Machine to Machine Applications,
   named Delete accounts. Choose the Auth0 Management API, tick only `delete:users`, and press Authorize. Copy its Client ID and
   Client Secret too. Sign-in keys can't do this, and these can do nothing else.

## 2. Google

1. At console.cloud.google.com create a project, then open Google Auth Platform and register the app: name Offherd, audience
   External, and an email address for support and for Google's notices.
2. Under Branding add the authorized domains `auth0.com` and `automated-investment-screener-acksd3ewrcgscdudeffuy9.streamlit.app`.
   Then fill in the home page, `https://automated-investment-screener-acksd3ewrcgscdudeffuy9.streamlit.app/`, and the privacy
   policy, the same address with `privacy` at the end. Without a privacy policy the Publish button stays gray. Don't add a logo:
   with one, Google limits sign-ins to 100 until it has reviewed the app.
3. Clients > Create client > Web application. Authorized JavaScript origin `https://YOUR_AUTH0_DOMAIN`, authorized redirect address
   `https://YOUR_AUTH0_DOMAIN/login/callback`. Copy the Client ID and Client Secret at once, because Google shows the full secret
   only then. To replace a lost one, press Add secret on the client's page (in a narrow window, behind the information button at the
   top right). Changes can take from five minutes to a few hours.
4. Under Audience, press Publish app.
5. In Auth0: Authentication > Social > Google. Paste Google's Client ID and Client Secret, keep only the basic profile, turn it on
   for Offherd, and press Try Connection.

Until Google has verified the brand, its sign-in screen shows Auth0's address instead of the name Offherd.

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
delete_client_id = "PASTE_DELETE_CLIENT_ID"
delete_client_secret = "PASTE_DELETE_CLIENT_SECRET"
```

All three `[auth.*]` parts use the keys of the Auth0 application Offherd, not Google's or Apple's. `contact` is shown to everyone on the Privacy page.

Sign up, sign out, sign in and delete an account on the live app with each button. Only then set `lock_pages = true`. Setting it
back to `false` opens every page again at once.

## Limits to know

- Streamlit Community Cloud's terms (November 2025) allow apps that handle personal data only for personal, non-commercial use, bar
  data under stricter protection rules, naming financial information, and ask that keys be replaced at least every 90 days. That is
  why portfolios are not saved to an account, and why the app has to move to other hosting before it charges anyone.
- Auth0's own email sender is meant for testing: ten messages a minute, from no-reply@auth0user.net. An email service of your own
  can be connected later.
- Someone who signs up with Google and later with email has two accounts. Nothing depends on which one is used.
