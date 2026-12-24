import os
import time

# Dates without a zone depend on the zone of the computer, in upstream as well.
os.environ["TZ"] = "UTC"
time.tzset()
