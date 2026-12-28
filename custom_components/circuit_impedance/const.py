"""Names shared by the integration. The fields match the card's config."""

DOMAIN = "circuit_impedance"

CONF_VOLTAGE = "voltage"
CONF_POWER = "power"
CONF_CURRENT = "current"
CONF_INVERT = "invert"
CONF_GRID_STATUS = "grid_status"
CONF_UPDATE_INTERVAL = "update_interval"
CONF_MIN_STEP = "min_step"

# The description of the installation, in the entry's options
CONF_INSTALLATION = "installation"

DEFAULT_UPDATE_INTERVAL = 30
DEFAULT_MIN_STEP = 4

# Stored steps describe these. Changing one of them starts again.
MEASURED = (CONF_VOLTAGE, CONF_POWER, CONF_CURRENT, CONF_INVERT)
