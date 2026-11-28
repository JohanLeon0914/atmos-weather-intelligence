class WeatherAPIError(Exception):
    def __init__(self, code: str, message: str, *, status_code: int = 400, details=None):
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or []
        super().__init__(message)


class ProviderError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)
