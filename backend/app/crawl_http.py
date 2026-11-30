"""Bounded retry of read-only public calendar requests; no access-control retries."""
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


def read_public_calendar(request, *, context=None, timeout=15):
    for attempt in range(2):
        try:
            with urlopen(request, timeout=timeout, context=context) as response:
                return response.read()
        except (HTTPError, URLError, TimeoutError, ConnectionResetError) as error:
            transient = (isinstance(error, HTTPError) and error.code in {502,503,504}) or isinstance(error, (TimeoutError, ConnectionResetError)) or (isinstance(error, URLError) and isinstance(error.reason, (TimeoutError, ConnectionResetError)))
            if attempt or not transient:
                raise
            time.sleep(1)
