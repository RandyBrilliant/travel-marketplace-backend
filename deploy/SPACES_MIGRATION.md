# Moving uploads to DigitalOcean Spaces

Uploads start on the server disk (`MEDIA_STORAGE=local`). These steps copy them
to Spaces and then switch over. Nothing is deleted from the server, so going
back is one setting.

| Files | Access on Spaces |
| --- | --- |
| Tour images, itinerary PDFs and attachments, rich-text images, profile photos | Public |
| Passports, payment proofs | Private: signed links that expire (1 hour by default) |

## 1. Create the Space

In the DigitalOcean control panel:

1. **Spaces Object Storage → Create Bucket**, in the region closest to the server.
2. Set **File Listing** to **Restricted**. Otherwise anyone can list the names of all files.
3. Optional: enable the **CDN**. It serves only the public files.
4. **Access Keys → Create Access Key**. The app sets each file to public or
   private itself, so the key must be allowed to change file permissions (ACLs).
   If a limited "Read/Write/Delete" key gives `AccessDenied`, use a full-access key.

Never commit the keys or send them in chat. They belong only in `.env` on the server.

## 2. Deploy the code

Deploy as usual, with `MEDIA_STORAGE` still `local` (or not set). From this
moment passports and payment proofs open only through signed links.

## 3. Add the keys, but do not switch yet

In `.env` on the server:

```
MEDIA_STORAGE=local
SPACES_BUCKET=your-space-name
SPACES_REGION=sgp1
SPACES_ACCESS_KEY=...
SPACES_SECRET_KEY=...
# Only with the CDN enabled:
# SPACES_PUBLIC_DOMAIN=your-space-name.sgp1.cdn.digitaloceanspaces.com
```

Load them. This restarts the API for a few seconds:

```
docker compose -f docker-compose.prod.yml up -d
```

## 4. Copy the files

```
docker compose -f docker-compose.prod.yml exec api python manage.py copy_media_to_spaces --dry-run
docker compose -f docker-compose.prod.yml exec api python manage.py copy_media_to_spaces
```

The site stays online. The last line should say `Failed: 0`. A `MISSING` line
marked "not on this disk either" is a file that was already lost before the move.

## 5. Switch

Set `MEDIA_STORAGE=spaces` in `.env`, then load it and copy once more, to catch
files uploaded since step 4:

```
docker compose -f docker-compose.prod.yml up -d
docker compose -f docker-compose.prod.yml exec api python manage.py copy_media_to_spaces
```

Check that:

- a tour page shows its images, and their address contains `digitaloceanspaces.com`
- a new tour image upload works
- a passport opens from the admin booking page
- the same passport link **without** everything after `?` shows `AccessDenied`

## Going back

Set `MEDIA_STORAGE=local` and run `up -d` again. Files uploaded while on Spaces
exist only there, so download those first or they will not show.

## Afterwards

Keep `media_volume` for a few weeks as a fallback. When you remove it, old
`/media/` links keep working: they redirect to Spaces.

Spaces protects against a failed server, not against a file deleted by mistake.
