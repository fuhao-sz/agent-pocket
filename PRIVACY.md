# Privacy and access

Only pair devices belonging to people who may read your local agent sessions and run tasks with your accounts. This is a personal tool. A paired phone can see chats across projects. Registered folders constrain new sessions. They do not restrict access to existing chats.

- Session history stays in the agent stores. The app reads local indexes and JSONL files. Activity previews, message text, selected file contents, model usage and project names can reach paired devices over the configured connection. Do not depend on automatic masking to remove all personal information.
- The service stores device authorization digests, folder registrations and Windows-protected notification and peer data under its private data directory. Pairing lasts 30 days. Revoke a phone from the desktop Devices page. Remove peer authorizations on the other PC as needed.
- Uploads go to the chosen computer immediately, even before sending. Removing a draft attachment does not erase an uploaded copy. The service cleans uploads after approximately seven days. Agents may create additional copies. Live text, receipts, waiting messages and paused workers are held in memory. Stopping the service clears this state.
- Local dictation processes short recordings on the primary PC in memory. Browser dictation may send audio to the browser provider after permission. Agent requests can use external model providers and connected tools according to the selected agent configuration.
- Remote access uses Tailscale Serve inside your private network. The desktop admin page is local only. Keep the computer awake and the phone VPN connected. Do not expose the service to the public internet.
- Web Push uses the browser push provider. Notifications contain agent, status and a session reference. Private ntfy subscriptions use an individual private URL. Keep codes, QR screenshots, subscription links and console URLs private.
- Report issues with synthetic examples. Exclude real prompts, credentials, private network names, screenshots of personal sessions, database files and the data directory from public reports.
