# Wiki Viva v11.0.0

The Desk brings decisions and work into one place. Wikis with project areas open on
**Projects**. The home page shows the areas and what is overdue or due today. Open
a project to see its requests, activity, recent changes, next steps and connections.
**Deadlines** uses the same list. Wikis without areas keep their day view.

Review a list answer before saving it from a project. An agent request opens its
conversation. You choose where to send the text when the destination is unclear.
The draft stays on the page until you copy or send it yourself. A possible previous
answer is a hint to check. It never closes the request.

The old web cockpit, city, demo builder and Vercel preview have left the kit. The
Desk, snapshot format and local operator API remain. The standalone audit and
page graph also report problems reading folders or retired access settings.

## Upgrading

1. Check local scripts and deployments before switching. Remove calls to
   `wiki_build_demo.py` and `wiki_vercel_preview.py`. Existing users of the old
   client can keep an isolated checkout of the
   [last tree with the city and demo](https://github.com/kimlage/wiki-viva-kit/tree/e7a86074a9b6b7ad7adac775fa3b3ec4add6da57).
   Keep its original dependencies and served files separate. Use `wiki desk` for the
   Desk. Use `wiki web-server` for the API and supply your own built client if needed.
   Retiring the source code does not take an existing hosted site offline.
2. On a branch in a wiki with a lock and no kit copy, run `wiki use v11.0.0` and
   `wiki check`. A wiki with a kit copy uses the normal sync. Review its dry run for
   files removed under `apps/wiki-cockpit`. Preserve any local changes and repoint
   running clients before applying the sync. No page or answer migration is required.
3. Keep the existing project configuration or set up
   [areas and projects](https://github.com/kimlage/wiki-viva-kit/blob/v11.0.0/docs/references/guides/work.md#projects-across-the-desk).
   To put your own symbol on the local page and browser tab, set `desk_app.mark` to
   a small PNG under `assets/`. This is optional. The Mac app uses `desk_app.icon`
   for the Dock. Restart the service after a configuration change. Reinstall the Mac
   app with `wiki desk --install` to use an updated app icon.
4. Check the project view, deadlines and sources in a test wiki. Verify that a
   read-only session stays read-only. Bring the change through the wiki's review
   process. To roll back, revert the adoption change, including the optional
   `mark` setting, restart the service and reinstall the previous Mac app if needed.
