# Install and rollback

Before installation, determine the active Home Assistant configuration directory from the target's verified bind mount. Create and verify a Home Assistant backup and a separate copy of the existing `custom_components/daybetter_services` directory if present.

To roll back, stop Home Assistant, remove only the `custom_components/daybetter_services` directory installed by this project, restore any prior directory from the verified backup if it existed, then start Home Assistant. If the integration was configured, remove its config entry through Home Assistant before removing files when possible. Keep the exact repository commit and backup until startup and unrelated integrations are verified.

Record the full Git commit, backup identifier, pre-change state and post-change checks in the private deployment checkpoint.
