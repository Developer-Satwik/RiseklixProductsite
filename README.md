# riseklix.com

The Riseklix website. Netlify deploys the `public/` folder of the `main` branch.

- `public/` is the finished site. Don't edit it by hand: it is generated, and the next update replaces it.
- `netlify/functions/` holds the newsletter sign-up function. It needs `BEEHIIV_API_KEY` set in Netlify's environment variables.
- `netlify.toml` sets the publish folder and the functions folder.

Redirects are in `public/_redirects` and headers in `public/_headers`.

## Publishing an Insights batch

Add reviewed article sources under `editorial/articles/`. For a long-form batch, validate the exact files with
`python scripts/publish_insights.py --check editorial/articles/<slug>.json ...`, then repeat without
`--check` to render the canonical pages and update the Insights archive and sitemap. Include the new
sources and generated pages in the same commit. Do not rerender the older December 3 sources with this
long-form validator; their published HTML is preserved in the repository.

After deployment, verify the article, archive link and sitemap entry before using Google Search Console
to request indexing. Track each URL's submission and index status separately. IndexNow, a sitemap entry
and a successful deployment do not confirm that Google received an individual indexing request.
