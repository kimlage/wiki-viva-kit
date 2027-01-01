# Wiki Viva v12.0.1

A review of the whole kit found about fifty defects, and this version corrects them. Nothing new has to
be learned or configured.

- **Desk.** An item that leaves the list no longer closes the card that you have open. The words of another window
  appear in the open reason too. Focus, filters and open lists stay in place when the page reads again. **Previous**
  and **Next** pass items that are gone. Dates and **Leave until** read the same in the three languages.
- **Answers.** A password or a code among other words is refused when the question asks for one. Answers go to
  the address where `git push` goes. `wiki desk --open` says when no browser signed in, and whose desk is at the port.
- **Mac app.** Installing with `--shortcut` also renews the shortcut on the desktop, so its icon is the current one.
  The name of the app can change only in upper or lower case.
- **List of the day and Work.** Every request of the agents appears, also when two name the same file. Dates such as
  `1º/04` and "today and tomorrow" are read whole. A source read in the evening counts as read today.
- **Check.** Every usual form of a link is followed. A link written as an example does not need its page. Public
  pages with a comment in the header are checked, and the publication list can be in Portuguese or Spanish.
  A skipped job of GitHub no longer holds an integration.
- **Sources.** Text and CSV files of older Windows programs keep their accented letters, and a CSV file between
  semicolons keeps its decimal commas, except under some title lines that have commas too. Two sources with the same name keep a proposal each.
- **Actions.** Changing an action keeps its phone numbers, hours and dates as they were written.

## Upgrading

Existing pages, answers and settings work unchanged. Save drafts, update the kit and restart any separately managed
Desk service. On a Mac, reinstall the app and open it again. If the shortcut on the desktop still shows an older
icon, install it once with `wiki desk --install --shortcut`.

- `wiki check` may report a few things that it missed before: a public page with a comment after its `visibility`,
  an IBAN in groups of four, an encrypted private key, and the newer keys of OpenAI.
- The file of a new ingestion proposal ends with eight letters or digits of its source address. A new
  one also takes the place of a pending proposal of the same source that has the former name.
- `wiki ingest` stops with exit code 2 when the source is not there, is a folder, or has a recognized access secret in its address.
- With `--folder`, a CSV or a text in an older encoding that a former version captured may stop with
  `source_capture_differs`, because it is read better now. The blocker says how to take the new reading.
