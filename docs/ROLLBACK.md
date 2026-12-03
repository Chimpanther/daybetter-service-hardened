# Install and rollback

Home Assistant on Citadel uses `/mnt/fast/appdata/homeassistant` as the active `/config` directory. Before installation, create and verify a Home Assistant backup and a separate copy of the existing component directory if present.

To roll back, stop the Home Assistant container, remove only `/config/custom_components/daybetter_services` installed by this project, restore any prior directory from the verified backup if it existed, then start the container. If the integration was configured, remove its config entry through Home Assistant before removing files when possible. Keep the repository checkout and backup until startup and unrelated integrations are verified.

The exact Git commit, backup identifier, pre-change state and post-change checks belong in the Mission Control checkpoint for this deployment.
