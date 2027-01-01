"""Parser for Cloud Monitoring time series."""

from typing import Any


class TimeSeriesData:
    """Labels and first value of a Cloud Monitoring time series."""

    def __init__(self, ts: dict[str, Any]):
        """Parse an item of the timeSeriesData list of a response."""
        self.labels = ts.get('labelValues', [])
        value = ts.get('pointData', [])[0].get('values', [])[0]
        if 'doubleValue' in value:
            self.value = float(value['doubleValue'])
        else:
            self.value = int(value['int64Value'])

    def fst_label(self) -> Any:
        """Return the value of the first label."""
        return self.labels[0].get('stringValue')

    def snd_label(self) -> Any:
        """Return the value of the second label."""
        return self.labels[1].get('stringValue')
