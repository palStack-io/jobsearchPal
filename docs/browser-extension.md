# Send to Pal: the browser extension

A small Chrome extension (it also works in Edge and other Chrome-based browsers). On any job page, press it and the role
lands in your **Roles**, starred, with when it was posted and how many applied when the page shows it. It works with the
desktop app and with a server install.

![Send to Pal over a job posting](images/extension.png)

## Set it up

1. In jobsearchPal, open **Roles > + Add job > Send from your browser**.
2. Download `send-to-pal.zip` and unzip it.
3. In Chrome, open `chrome://extensions`, turn on **Developer mode** (top right), press **Load unpacked** and pick the
   `send-to-pal` folder.
4. Pin it: the puzzle piece in the toolbar, then the pin next to Send to Pal.
5. Press the button once, paste the connection code from the same page and press **Connect**. Chrome asks to let it
   reach your jobsearchPal's address: allow it.

It isn't in the Chrome Web Store yet, which is why it's loaded by hand.

## Use it

- **One job:** on the job's page, press **Send to Pal** (or <kbd>Alt Shift P</kbd>). Check the role, company and
  location it read, then press **Send to Pal**.
- **A list of jobs:** on a LinkedIn or Indeed search page, it lists every job on the page. Tick the ones you want and
  press **Send selected**.
- **Already applied?** A role you already applied to isn't added again; the button tells you when you applied.

It knows LinkedIn, Indeed, Glassdoor, Wellfound, Dice, ZipRecruiter, Built In and companies' own careers pages. On
anything else, it fills in what it can, or select the job text first and press it again.

Each role you send is starred. The next morning run looks for it on the company's own site and offers it to your coach.

## What it reads, and what its key can do

- **Only the page you press it on**, when you press it, in your own signed-in browser. It never browses, scrolls or
  signs in to a job site by itself, so it stays within what LinkedIn and the other boards allow.
- **Its key opens one door.** The connection code holds a key (`PAL_SEND_KEY` in `data/secrets.json`) that works only
  for `POST /api/send`: it can add or update roles, nothing else. Anyone with the code can do that, so keep it to
  yourself. **Make a new key** on the setup page locks the old one out.
- **Its permissions:** `activeTab` and `scripting` (to read the page you pressed it on), `storage` (to keep the
  connection), and access to your jobsearchPal's address, which Chrome asks you for once.

The code is in [`extension/`](../extension).
