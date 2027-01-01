"""Parser for Cloud Monitoring time series."""

from typing import Any


class TimeSeriesData:
    """Labels and first value of a Cloud Monitoring time series."""

    def __init__(self, ts: dict[str, Any]):
        self.labels = ts.get('labelValues', [])
        value = ts.get('pointData', [])[0].get('values', [])[0]
        if 'doubleValue' in value:
            self.value = float(value['doubleValue'])
        else:
            self.value = int(value['int64Value'])

    def first_label(self) -> Any:
        return self.labels[0].get('stringValue')

    def second_label(self) -> Any:
        return self.labels[1].get('stringValue')
