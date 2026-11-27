# Connecting Instagram (official OAuth, no password)

## Requirements
- @Akhuzai must be a **Professional** account (Creator or Business).
- For **Facebook Login** (recommended), the account must be linked to a Facebook Page (Accounts Center → Accounts / Instagram → Settings → Account type and tools).

## 1. Create the Meta app
1. Go to https://developers.facebook.com/apps → **Create app** → *Other* → **Business**.
2. Add the **Instagram** product → **API setup with Facebook login**. (The alternative is "API setup with Instagram login", which doesn't need a Page but can't like comments, use the Audio API or Business Discovery.)
3. Under **Facebook Login → Settings → Valid OAuth Redirect URIs**, add exactly what Setup shows. The default is `https://<your-LAN-IP>:8765/api/ig/oauth/callback`. `https://localhost:8765/api/ig/oauth/callback` also works if you authorize on the host computer.
4. Under **App settings → Basic**, copy the App ID and App Secret into **Setup → step 2**.
5. While the app is in **Development** mode, your own account (as an app admin or tester) can use all permissions. That's enough for personal use. See META_APP_REVIEW.md if Meta requires Advanced Access.

## 2. Authorize
Setup → step 3 → **Open Instagram authorization**. Log in on Meta's own page and approve. The app requests:

`instagram_basic, instagram_manage_comments, instagram_manage_insights, instagram_content_publish, instagram_manage_engagement, pages_show_list, pages_read_engagement, business_management`

No messaging permission is ever requested. If one shows up on the token anyway, the app ignores it and the Policy audit flags it.

If your browser can't return to the app (for example, an untrusted self-signed certificate), copy the full address you ended up on and paste it into **Finish** in step 3.

## 3. Tokens
- **Facebook Login:** the app exchanges for a long-lived user token and stores the **Page token**, which doesn't expire. It only stops working if you change your Facebook password or remove the app. If that happens, the app shows *requires reconnection* and pauses Instagram jobs.
- **Instagram Login:** a 60-day token, refreshed automatically by the Account Health agent once it's within 20 days of expiry.

## Declined permissions
If you un-tick a permission, the matching features show **requires permission** in the Capability matrix. Everything else keeps working.
