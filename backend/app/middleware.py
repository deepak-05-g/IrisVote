from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_REQUEST_BODY_BYTES = 12 * 1024 * 1024


class RequestBodyLimitMiddleware:
    def __init__(self, app: ASGIApp, max_body_bytes: int):
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        content_lengths = [
            value
            for name, value in scope.get("headers", [])
            if name.lower() == b"content-length"
        ]
        if len(content_lengths) > 1:
            await self._reject(
                scope, receive, send, 400, "Invalid Content-Length header."
            )
            return
        if content_lengths:
            try:
                content_length = int(content_lengths[0])
            except ValueError:
                await self._reject(
                    scope, receive, send, 400, "Invalid Content-Length header."
                )
                return
            if content_length < 0:
                await self._reject(
                    scope, receive, send, 400, "Invalid Content-Length header."
                )
                return
            if content_length > self.max_body_bytes:
                await self._reject(
                    scope,
                    receive,
                    send,
                    413,
                    "Request body exceeds the allowed size.",
                )
                return

        received_bytes = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > self.max_body_bytes:
                    raise RequestBodyTooLarge
            return message

        async def tracked_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except RequestBodyTooLarge:
            if not response_started:
                await self._reject(
                    scope,
                    receive,
                    send,
                    413,
                    "Request body exceeds the allowed size.",
                )

    @staticmethod
    async def _reject(
        scope: Scope,
        receive: Receive,
        send: Send,
        status_code: int,
        message: str,
    ) -> None:
        response = JSONResponse(
            status_code=status_code,
            content={"detail": message},
        )
        await response(scope, receive, send)


class RequestBodyTooLarge(Exception):
    pass
