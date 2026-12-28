/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
/* Prepare a photograph for the assistant: downscale, re-encode, base64.
 *
 * This happens in the browser and not on the server for two reasons. The
 * server has no image library and is not getting one — the runtime is fastapi,
 * uvicorn and python-multipart, and keeping that list at three is what makes
 * the container small enough to be uninteresting. And the phone is where the
 * problem is: a modern camera hands over a 12-megapixel, 4 MB HEIC or JPEG,
 * which is slow to upload over a tunnel, over the providers' per-image limits,
 * and no more readable than a fifth of the size.
 *
 * 1568px is not arbitrary. It is the longest edge the vision models actually
 * use; anything larger is scaled down at the far end anyway, so sending it
 * spends the user's upload and the operator's tokens for an identical answer.
 *
 * Everything is re-encoded as JPEG regardless of what came in. Drawing to a
 * canvas is also what launders the format: iOS hands over HEIC, which no
 * provider accepts, and the browser has already decoded it by the time we get
 * a bitmap. The cost is that a PNG screenshot of a table picks up JPEG
 * artefacts, which is why the quality is 0.82 and not lower — text has to stay
 * legible, that being the entire point.
 */
export type ChatImage = {
  mime: string
  data: string        // base64, no data: prefix
  preview: string     // data: URL, for the thumbnail — never sent
  name: string
}

export const MAX_CHAT_IMAGES = 4
const MAX_EDGE = 1568
const QUALITY = 0.82

/** Decode to a bitmap. createImageBitmap is the fast path and handles EXIF
 *  orientation; Safari only grew `imageOrientation` support recently, so the
 *  <img> fallback is still load-bearing on older iOS. */
async function decode(file: File): Promise<CanvasImageSource & { width: number; height: number }> {
  if ('createImageBitmap' in window) {
    try {
      return await createImageBitmap(file, { imageOrientation: 'from-image' } as any)
    } catch { /* fall through — some builds reject the options bag */ }
  }
  const url = URL.createObjectURL(file)
  try {
    return await new Promise((res, rej) => {
      const img = new Image()
      img.onload = () => res(img)
      img.onerror = () => rej(new Error('cannot read this image'))
      img.src = url
    })
  } finally {
    // Revoking immediately is safe: the bitmap is already decoded, and not
    // revoking leaks the whole file for the lifetime of the document.
    setTimeout(() => URL.revokeObjectURL(url), 0)
  }
}

export async function prepare(file: File): Promise<ChatImage> {
  const src = await decode(file)
  const scale = Math.min(1, MAX_EDGE / Math.max(src.width, src.height))
  const w = Math.max(1, Math.round(src.width * scale))
  const h = Math.max(1, Math.round(src.height * scale))

  const canvas = document.createElement('canvas')
  canvas.width = w; canvas.height = h
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('cannot read this image')
  // A photographed page is mostly white; without this, any transparency in the
  // source turns black and takes the text with it.
  ctx.fillStyle = '#fff'
  ctx.fillRect(0, 0, w, h)
  ctx.drawImage(src as CanvasImageSource, 0, 0, w, h)
  if ('close' in src && typeof (src as any).close === 'function') (src as any).close()

  const url = canvas.toDataURL('image/jpeg', QUALITY)
  const comma = url.indexOf(',')
  if (comma < 0) throw new Error('cannot read this image')
  return {
    mime: 'image/jpeg',
    data: url.slice(comma + 1),
    preview: url,
    name: file.name || 'photo.jpg',
  }
}
