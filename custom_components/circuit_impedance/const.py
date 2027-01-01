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
# Beside it in the options, because it is not about the installation, so exports
# leave it out. Only there if it is not the default
CONF_STEPS_NEEDED = "steps_needed"
CONF_LEARNING_DAYS = "learning_days"
# The limits for comparing voltage sensors have the names in calibration.py, and
# those for an unusual voltage the names in watch.py

DEFAULT_UPDATE_INTERVAL = 30
DEFAULT_MIN_STEP = 4
# Loads on circuits are smaller than those of the whole house
DEFAULT_ITEM_MIN_STEP = 2
# Load steps before a resistance is shown. Every build has the same default.
# People can choose fewer for a trial, but not so few that the median means little
DEFAULT_STEPS_NEEDED = 20
STEPS_NEEDED_LIMITS = (5, 50)
