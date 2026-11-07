from django.core.files.uploadhandler import FileUploadHandler, StopUpload


class BoundedUploadHandler(FileUploadHandler):
    """Bound streaming file bytes as well as trusting no MIME header."""
    def __init__(self, request=None):
        super().__init__(request)
        self.total = 0
        self.file_count = 0

    def new_file(self, *args, **kwargs):
        self.file_count += 1
        if self.file_count > 5:
            self.request.upload_limit_exceeded = True
            raise StopUpload(connection_reset=False)
        super().new_file(*args, **kwargs)
        self.current = 0

    def receive_data_chunk(self, raw_data, start):
        self.current += len(raw_data)
        self.total += len(raw_data)
        if self.current > 5 * 1024 * 1024 or self.total > 25 * 1024 * 1024:
            self.request.upload_limit_exceeded = True
            raise StopUpload(connection_reset=False)
        return raw_data

    def file_complete(self, file_size):
        return None
