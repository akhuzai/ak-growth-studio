# Meta App Review (only if needed)

For a **single owner using their own account**, an app in Development mode with you as admin usually has the access it needs (standard access to your own data). You need App Review / Advanced Access only if Meta requires it for a permission, or if other people will use the app.

⚠ Requirements change. Check the current *Permissions Reference* and *App Review* pages before submitting.

| Permission | Why the app needs it | Reviewer demo |
|---|---|---|
| `instagram_basic` | Read your profile and media for analytics | Show Reels Intelligence listing your posts |
| `instagram_manage_insights` | Views, reach, shares, saves, watch time, skip rate | Show Account Analytics and the media metrics drawer |
| `instagram_manage_comments` | Read public comments; post public replies; hide spam (optional) | Show the Public Comment Center posting an owner-approved reply |
| `instagram_manage_engagement` | Like eligible public comments on your own media | Show a comment being auto-liked and the action history |
| `instagram_content_publish` | Publish Reels you approved (optional, off by default) | Show the Approved queue publishing a Reel |
| `pages_show_list`, `pages_read_engagement`, `business_management` | Find the Page linked to the Instagram account; Business Discovery | Show the connection step |

Submission checklist:
1. Privacy policy URL. A simple page saying the app is private, single-user, stores data locally and doesn't access DMs.
2. Screencast of each permission in use (the reviewer demos above).
3. Business verification, if Meta asks for it.
4. Data use statement: data is stored only on the owner's computer, used only for the owner's analytics, never sold or used to train general-purpose models.
5. Explicitly state: **"The app does not use any messaging permissions or the Messenger/Instagram Messaging APIs."**
