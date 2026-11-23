from collections.abc import AsyncIterable, AsyncIterator
from pathlib import Path
from typing import Final

import aiofiles

FILE_READ_CHUNK_SIZE: Final[int] = 64 * 1024


async def read_file_in_chunks(path: Path) -> AsyncIterator[bytes]:
    async with aiofiles.open(path, "rb") as file:
        while True:
            chunk = await file.read(FILE_READ_CHUNK_SIZE)
            if len(chunk) == 0:
                break
            yield chunk


async def write_file_from_chunks(path: Path, chunks: AsyncIterable[bytes]) -> None:
    async with aiofiles.open(path, "wb") as file:
        async for chunk in chunks:
            await file.write(chunk)
