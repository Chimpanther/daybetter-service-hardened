# Install and rollback

Take a Home Assistant backup first, and keep a copy of any existing `custom_components/daybetter_services` folder.

To roll back, stop Home Assistant, remove the `custom_components/daybetter_services` folder this install added, put the old copy back if you had one, and start Home Assistant again. If you already set up the integration, remove that entry in the UI first when you can.

Keep a note of the git commit you installed and the backup you took until you're sure everything else still works.
