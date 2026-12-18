# Included in every location that sets its own headers (nginx does not inherit
# add_header into a location that has add_header of its own).
add_header X-Content-Type-Options "nosniff" always;
add_header X-Frame-Options "DENY" always;
add_header Referrer-Policy "strict-origin-when-cross-origin" always;
# The operator view needs geolocation on this origin only.
add_header Permissions-Policy "geolocation=(self), camera=(), microphone=(), payment=()" always;
# Map tiles come from tile.openstreetmap.org. If VITE_MAP_TILE_URL points elsewhere,
# add that host to img-src. Leaflet sets inline styles, hence 'unsafe-inline' for styles.
add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https://tile.openstreetmap.org https://*.tile.openstreetmap.org; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'" always;
