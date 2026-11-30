# Vision

Image input for the Messages API (`/v1/messages`).

---

## Image Source Types

Three `source.type` values for `image` content blocks:

| `source.type` | When to use | Platform availability |
|---|---|---|
| `base64` | Inline bytes; works everywhere | All platforms |
| `url` | Reference image hosted online | Claude API only |
| `file` | Reference uploaded file by ID | Claude API only (not Bedrock/Google) |

**Ordering:** Place images before text in content blocks for best results.

---

## Base64 Source

```python
message = client.messages.create(
    model="claude-opus-5-5",
    max_tokens=1024,
    messages=[{
        "role": "user",
        "content": [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",  # image/jpeg | image/png | image/gif | image/webp
                    "data": "<base64-encoded-bytes>",
                },
            },
            {"type": "text", "text": "Describe this image."},
        ],
    }],
)
```

---

## URL Source

```python
message = client.messages.create(
    model="claude-opus-5-5",
    max_tokens=1024,
    messages=[{
        "role": "user",
        "content": [
            {
                "type": "image",
                "source": {
                    "type": "url",
                    "url": "https://example.com/image.jpg",
                },
            },
            {"type": "text", "text": "Describe this image."},
        ],
    }],
)
```

---

## Files API Source

Upload once, reference many times. Keeps payload small in multi-turn conversations — base64 bytes are resent on every turn.

```python
# Upload once
with open("image.jpg", "rb") as f:
    file_upload = client.files.upload(file=("image.jpg", f, "image/jpeg"))

# Reference by ID in messages
message = client.messages.create(
    model="claude-opus-5-5",
    max_tokens=1024,
    messages=[{
        "role": "user",
        "content": [
            {
                "type": "image",
                "source": {"type": "file", "file_id": file_upload.id},
            },
            {"type": "text", "text": "Describe this image."},
        ],
    }],
)
```

---

## Multiple Images

```python
messages=[{
    "role": "user",
    "content": [
        {"type": "text", "text": "Image 1:"},
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": img1}},
        {"type": "text", "text": "Image 2:"},
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": img2}},
        {"type": "text", "text": "How are these different?"},
    ],
}]
```

Label images (`Image 1:`, `Image 2:`) so you can reference them by name in follow-ups. In multi-turn conversations, images from earlier turns remain accessible without resending.

---

## Supported Formats

`image/jpeg`, `image/png`, `image/gif`, `image/webp`

Animated GIFs/WebP: only the first frame is used.

---

## Limits

### Per-Request Counts

| Context | Max images |
|---|---|
| claude.ai per message | 20 |
| API (models with 200k-token context) | 100 |
| API (all other models) | 600 |

> **Request size cap:** 128 MB total request size on the Claude API. For many large images, use the Files API.

### Per-Image Size

| Platform | Max size |
|---|---|
| Claude API | 10 MB (base64-encoded) |
| Amazon Bedrock | 5 MB (base64-encoded) |
| claude.ai | 10 MB |

### Max Dimensions

8000×8000 px per image.

**Stricter dimension limit for >20 images:** When a single request contains more than 20 `image` blocks (including images in `tool_result` content and, on Bedrock/Google, PDFs), a stricter per-image pixel limit applies to every image in the request. Keep each dimension under 3,000 px, or stay at 20 or fewer image/document blocks.

---

## Token Cost (Resolution Tiers)

Claude processes images as 28×28 px patches ("visual tokens"). Cost = `⌈width/28⌉ × ⌈height/28⌉`.

| Tier | Models | Max long edge | Max visual tokens |
|---|---|---|---|
| High-resolution | Claude 4.7 and later | 2,576 px | 4,784 |
| Standard | All earlier models | 1,568 px | 1,568 |

Images exceeding the limits are auto-downscaled (preserving aspect ratio) before processing.

| Image | Standard tokens | High-res tokens |
|---|---|---|
| 200×200 | 64 | 64 |
| 1000×1000 | 1,296 | 1,296 |
| 1920×1080 | 1,560 (downscaled) | 2,691 |
| 3840×2160 | 1,560 (downscaled) | 4,784 (downscaled) |

High-resolution uses up to ~3× more tokens. Downsample before sending if full fidelity is not needed.

**Exception:** `tool_result` images for computer-use and browser-use toolsets are **rejected** (not downscaled) if they exceed the model's limits. Resize those in your application before returning them.

---

## Quality Guidance

| Issue | Recommendation |
|---|---|
| Blurry or pixelated | Use clear images; model accuracy degrades below ~200 px |
| Important text | Keep text legible and not cropped; heavy JPEG compression makes text hard to read |
| Oversized images | Pre-resize or crop; set `transformations: {"oversized_image": "error"}` on the block to get an error instead of silent downscale |
| Multi-turn payloads growing | Upload with Files API and reference by `file_id` |

---

## Limitations

- Cannot name people in images (Usage Policy)
- May hallucinate on low-quality, rotated, or very small (<200 px) images
- Coordinate/localization outputs are approximate
- Approximate counting — not precise for large numbers of small objects
- Cannot determine whether an image is AI-generated
- Does not process explicit or inappropriate content
- Not designed for complex diagnostic medical scans (CT/MRI)
- Does not read or receive image metadata

---

## Platform Notes

| Platform | Restriction |
|---|---|
| Amazon Bedrock | Base64 only; 5 MB per image; lower total request size |
| Google Cloud (Google managed) | Base64 only; 5 MB per image; lower total request size |
| Microsoft Foundry | No special restrictions documented |
