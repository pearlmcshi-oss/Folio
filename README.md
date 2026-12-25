[README.md](https://github.com/user-attachments/files/36846664/README.md)
# Share Folio with Google sign-in

You need a GitHub account and a Google account. Friends only need a Google account to open their library. The public link opens a sign-in screen. Each verified Google account starts with an empty Folio library. Existing desktop libraries stay on their computers.

## 1. Put the web build online

1. Extract Folio-Web.zip into an **empty** folder. Keep the original STORM folder, your private library, credentials and downloaded Google files out of it.
2. Create a [new GitHub repository](https://github.com/new). A public repository makes the app source visible to everyone. Upload only the extracted web build. Keep the folder structure, including .streamlit/config.toml and storm/. Check that app.py and requirements.txt appear at the repository root. GitHub Desktop can add the entire folder, including hidden files.
3. Sign in to [Streamlit Community Cloud](https://share.streamlit.io/) using GitHub. [Create an app](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy) from that repository and branch. Set the entry file to **app.py**, choose an available subdomain and select **Python 3.12** in Advanced settings. Deploy with public visibility. The app stays locked until you configure Google.
4. Copy the final address, such as https://folio-example.streamlit.app. Use your own address throughout the next steps.

## 2. Set up storage without billing

1. Create a dedicated project in [Firebase](https://console.firebase.google.com/). Stay on Spark with billing disabled. Skip Analytics. Open Firestore Database and create the **(default)** database in Standard edition, Native mode, in a nearby region. Choose production mode and keep browser reads and writes denied. The server accesses Firestore via IAM.
2. In [Google Cloud service accounts](https://console.cloud.google.com/iam-admin/serviceaccounts), select that same project. Create a dedicated account called folio-storage and grant **Cloud Datastore User** (roles/datastore.user). This role grants data access across the project, so use a separate project for Folio.
3. Open that account, select Keys, Add key, Create new key, JSON. Save the file privately outside the repository. If a managed account forbids keys, use a personal project where you have permission.

## 3. Set up Google sign-in

1. Select the same project in [Google Auth Platform](https://console.cloud.google.com/auth/overview). Configure Folio branding, support and contact emails. Choose **External** audience. Use only basic identity scopes (openid, email and profile). Add your own test accounts while testing.
2. Under [Clients](https://console.cloud.google.com/auth/clients), create a **Web application** client. Add the exact authorized redirect URI by appending **/oauth2callback** to your site address. For the example above this is https://folio-example.streamlit.app/oauth2callback without a trailing slash. Download the web client JSON privately when creating it.
3. On your computer open PowerShell in the original STORM folder. Run the following command and paste the site address and the two file paths when prompted. The helper runs locally and writes a new private TOML file in your home folder.

    ~~~powershell
    .venv\Scripts\python.exe hosted\make_secrets.py
    ~~~

    From an extracted web build with Python 3.12 you can also run **py -3.12 make_secrets.py**. The file secrets.example.toml shows the expected format for manual setup.
4. In Streamlit open your app settings, Secrets. Paste the entire generated TOML file contents, save and reboot the app. Never put these values in GitHub, a chat, or a screenshot. Keep all three files private. Rotate the credentials if exposed.
5. Test with two accounts in separate browser profiles. Sign in, open **Full research desk**, choose **Find sources** and try a topic with Wikipedia Focus. Refresh and check My Library. Verify a second account cannot see that project, including via a copied project URL. Check sign-out and return to the first account.
6. For open access, move the External audience to **In production** in [Audience](https://console.cloud.google.com/auth/audience) and complete any [Google production requirements](https://developers.google.com/identity/protocols/oauth2/production-readiness/overview), including applicable privacy notices and domain checks. Test with a Google account outside the test list. Share the base Streamlit address. Anyone with a verified Google account can now use Folio, including people who receive a forwarded link.

## Limits and privacy

Select **Save source** on an interview, article reference or source card. **Source Library** lets you find saved links and excerpts across projects. Removing a bookmark leaves citations intact. Deleting a project keeps its saved sources. For complete account deletion, also delete the account's **bookmarks** subcollection.

Before research, open **Choose brainstorming personas** or **Choose discussion personas**. Select or type up to five roles, or leave the selection blank for automatic suggestions. Co-STORM lets you change the panel for future rounds. The user and moderator are separate. Each extra specialist can increase API usage.

For a first session, open Create New Article, enter a topic and select **Free source digest**. This runs a fresh keyless search with DuckDuckGo and public fallbacks. The Sources tab ranks excerpts and links to the originals. No AI provider is needed.

For eligible adults, Research settings offers [Groq](https://console.groq.com/keys) for writing and [You.com](https://you.com/platform) in Ordered sources for optional search. Check [Groq limits](https://console.groq.com/docs/rate-limits) and [You.com credits](https://you.com/docs/administration/billing). Set estimated prices or explicitly authorize individual unpriced services only after checking your plan. Unpriced requests bypass Folio's dollar cap. For zero cost, keep provider billing disabled. The shared build omits Gemini because [Google's API terms](https://ai.google.dev/gemini-api/terms) restrict use in apps likely to reach under-18s.

- [Streamlit Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud) can sleep or restart. Folio allows one running research job per server process, up to 30 minutes. Interrupted jobs can take 10 minutes to show as interrupted. Download important work.
- [Firestore free quotas](https://firebase.google.com/docs/firestore/quotas) are shared across users. The free allowance includes 1 GiB of storage, 50,000 reads and 20,000 writes per day. With billing disabled, exhaustion can block saves or reads. Monitor the Usage tab. Each compressed Folio project is limited to 950,000 bytes.
- The operator controls the database and can access stored content. Folio uses a hash of Google's stable account ID to separate projects and templates. Data lives in this Firestore project, outside Google Drive. Users can delete idle projects from My Library. For account deletion the operator must also delete the user's projects subcollection and account document.
- Search queries go to selected providers. Writing and expert discussions require each user's own supported AI API key. Keys pass through the app server for that session. Only use a trusted deployment. Set provider spending limits and estimated prices in Advanced settings. Google sign-in does not include AI credits.
- For redirect errors compare the final site URL with both the Google client and Streamlit redirect_uri. See [Streamlit login](https://docs.streamlit.io/develop/api-reference/user/st.login). For database permission errors check the project ID, default database and service account role.
