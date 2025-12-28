
import json
import re
import urllib.parse
import scrapy




HEADERS = {
    'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
    'accept-language': 'en-US,en;q=0.9,pl;q=0.8',
    'cache-control': 'max-age=0',
    'priority': 'u=0, i',
    'referer': 'https://www.cars.com/vehicledetail/0b938eb8-b1f2-48f8-a460-52ef92b381af/',
    'sec-ch-ua': '"Chromium";v="140", "Not=A?Brand";v="24", "Google Chrome";v="140"',
    'sec-ch-ua-mobile': '?0',
    'sec-ch-ua-platform': '"Windows"',
    'sec-fetch-dest': 'document',
    'sec-fetch-mode': 'navigate',
    'sec-fetch-site': 'same-origin',
    'sec-fetch-user': '?1',
    'upgrade-insecure-requests': '1',
    'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36',
    # cookies intentionally omitted
}


class CarsSpider(scrapy.Spider):
    name = "car"
    custom_settings = {
        'ROBOTSTXT_OBEY': False,
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # prevent re-processing the same detail URLs and search pages
        self.seen_detail_urls = set()
        self.seen_search_urls = set()
        # safety limit per search (adjust if you need more pages)
        self.max_pages_per_search = 250

    def start_requests(self):
        try:
            with open("car.json", "r", encoding="utf-8") as f:
                config = json.load(f)
        except Exception as e:
            self.logger.error("Failed to read car.json: %s", e)
            return

        zip_code = config.get("zip")
        searches = config.get("searches", [])

        for s in searches:
            make = s.get("make")
            models = s.get("models", [])
            start_year = s.get("startYear")
            end_year = s.get("endYear")

            params = [
                ("include_shippable", "false"),
                ("maximum_distance", "all"),
                ("page", "1"),
                ("page_size", "100"),
                ("sort", "best_match_desc"),
                ("stock_type", "used"),
                ("year_max", str(end_year) if end_year else ""),
                ("year_min", str(start_year) if start_year else ""),
                ("zip", str(zip_code) if zip_code else ""),
            ]

            params.insert(1, ("makes[]", make))
            for m in models:
                params.append(("models[]", f"{make}-{m}"))

            url = "https://www.cars.com/shopping/results/?" + urllib.parse.urlencode(params, doseq=True)
            meta = {"search": {"make": make, "models": models, "page": 1}}
            # do NOT use dont_filter here so Scrapy can de-duplicate if necessary
            yield scrapy.Request(
                url,
                callback=self.parse_search,
                headers=HEADERS,
                meta=meta,
            )

    def parse_search(self, response):
        search_meta = response.meta.get("search", {})
        page = int(search_meta.get("page", 1))

        # if we already processed this exact search page URL, stop to avoid loops
        normalized_search_url = response.url.split('#')[0]
        if normalized_search_url in self.seen_search_urls:
            self.logger.info("Already processed search page (skipping): %s", normalized_search_url)
            return
        self.seen_search_urls.add(normalized_search_url)

        hrefs = response.css('div[class="vehicle-details"] a[data-linkname="vehicle-listing"]::attr(href)').getall()
        if not hrefs:
            hrefs = response.css('div.gallery-view-all spark-button::attr(href)').getall()

        hrefs = [h for h in hrefs if h and "/vehicledetail/" in h]

        if not hrefs:
            self.logger.info("No detail links found on page %s for %s — stopping pagination.", page, search_meta.get("make"))
            return

        # queue unique detail pages only
        new_count = 0
        for href in hrefs:
            detail_url = response.urljoin(href)
            if detail_url in self.seen_detail_urls:
                continue
            self.seen_detail_urls.add(detail_url)
            new_count += 1
            yield scrapy.Request(detail_url, callback=self.parse_detail, headers=HEADERS)

        self.logger.info("Page %s: found %d hrefs, queued %d new detail(s).", page, len(hrefs), new_count)

        # Safety: if we've queued no NEW detail pages, stop pagination to prevent infinite loops
        if new_count == 0:
            self.logger.info("No new detail pages on page %s — stopping pagination for this search.", page)
            return

        # go to next page: increment page param in URL
        parsed = urllib.parse.urlparse(response.url)
        qs = urllib.parse.parse_qs(parsed.query)
        next_page = page + 1

        # safety stop if pages exceed limit
        if next_page > self.max_pages_per_search:
            self.logger.info("Reached max_pages_per_search=%d for search %s — stopping.", self.max_pages_per_search, search_meta.get("make"))
            return

        qs['page'] = [str(next_page)]
        new_query = urllib.parse.urlencode(qs, doseq=True)
        next_url = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, new_query, parsed.fragment))

        # If the site redirected us back to page=1 or next_url already seen, stop to avoid loops
        if ("page=1" in next_url and next_page != 1) or (next_url in self.seen_search_urls):
            self.logger.info("Next URL looks like a redirect back to start or already-seen: %s — stopping pagination.", next_url)
            return

        # carry forward meta and request the next page (do not set dont_filter)
        new_meta = response.meta.copy()
        new_meta['search'] = search_meta.copy()
        new_meta['search']['page'] = next_page

        yield scrapy.Request(next_url, callback=self.parse_search, headers=HEADERS, meta=new_meta)

    def parse_detail(self, response):
        text = response.text

        # try extracting the JSON within the known script
        script_text = response.xpath('//script[@id="CarsWeb.ListingController.show"]/text()').get()
        if not script_text:
            m = re.search(r'<script[^>]*id=["\']CarsWeb\.ListingController\.show["\'][^>]*>(.*?)</script>', text, re.DOTALL | re.IGNORECASE)
            script_text = m.group(1) if m else None

        parsed_json = {}
        if script_text:
            script_text = script_text.strip()
            script_text = script_text.strip('; \n\r\t')
            try:
                parsed_json = json.loads(script_text)
            except Exception as exc:
                self.logger.warning("Primary JSON parse failed on %s: %s", response.url, exc)
                m2 = re.search(r'"vehicleInfo"\s*:\s*(\{.*?\})\s*(?:,|\})', script_text, re.DOTALL)
                if m2:
                    try:
                        parsed_json = {"vehicleInfo": json.loads(m2.group(1))}
                    except Exception:
                        parsed_json = {}

        # pull vehicleInfo and dimensions
        vehicle_info = {}
        dimensions = {}
        sf = parsed_json.get("shopperFinancingConfig") or parsed_json.get("shopperFinancingConfig", {})
        if isinstance(sf, dict) and "vehicleInfo" in sf:
            vehicle_info = sf.get("vehicleInfo", {}) or {}
        cs = parsed_json.get("callSourceDniMetadata") or parsed_json.get("callSourceDniMetadata", {})
        if isinstance(cs, dict) and "dimensions" in cs:
            dimensions = cs.get("dimensions", {}) or {}
        if not vehicle_info and isinstance(parsed_json.get("vehicleInfo"), dict):
            vehicle_info = parsed_json.get("vehicleInfo", {})

        # helper to pick first item if list
        def pick(val):
            if val is None:
                return None
            if isinstance(val, list):
                return val[0] if val else None
            return val

        # helper for css text
        def qa_text(sel):
            return response.css(sel + "::text").get(default="").strip() or None

        item = {}
        item["url"] = response.url

        # 1) Prefer JSON values, then DOM fallbacks.

        # --- YEAR / MAKE / MODEL / TRIM from JSON first, else parse H1 ---
        item["trim"] = vehicle_info.get("trim") or pick(dimensions.get("trim")) or None
        item["make"] = vehicle_info.get("make") or pick(dimensions.get("make")) or None
        item["year"] = vehicle_info.get("year") or dimensions.get("year") or None
        item["model"] = vehicle_info.get("model") or pick(dimensions.get("model")) or None

        # If any of year/make/model/trim missing, try DOM fallback from h1.listing-title
        h1_text = response.css('h1.listing-title::text').get()
        if h1_text:
            h1_text = h1_text.strip()
            # parse year at start if present
            if not item.get("year"):
                m = re.match(r'^\s*(\d{4})\b', h1_text)
                if m:
                    try:
                        item["year"] = int(m.group(1))
                    except Exception:
                        item["year"] = m.group(1)
            # parse remainder after year
            remainder = re.sub(r'^\s*\d{4}\s*', '', h1_text).strip()
            if remainder and (not item.get("make") or not item.get("model") or not item.get("trim")):
                two_word_makes = {
                    "alfa romeo", "aston martin", "land rover", "mercedes benz", "mercedes-benz",
                    "rolls royce", "mini cooper", "mclaren", "landrover",
                }
                parts = remainder.split()
                parsed_make = None
                parsed_model = None
                parsed_trim = None
                if len(parts) >= 2:
                    if len(parts) >= 3:
                        candidate_make = f"{parts[0]} {parts[1]}".lower()
                        if candidate_make in two_word_makes:
                            parsed_make = f"{parts[0]} {parts[1]}"
                            parsed_model = parts[2]
                            if len(parts) > 3:
                                parsed_trim = " ".join(parts[3:])
                        else:
                            parsed_make = parts[0]
                            parsed_model = parts[1]
                            if len(parts) > 2:
                                parsed_trim = " ".join(parts[2:])
                    else:
                        parsed_make = parts[0]
                        parsed_model = parts[1]
                        parsed_trim = None

                if not item.get("make") and parsed_make:
                    item["make"] = parsed_make
                if not item.get("model") and parsed_model:
                    item["model"] = parsed_model
                if not item.get("trim") and parsed_trim:
                    item["trim"] = parsed_trim

        # --- Mileage: JSON then DOM p.listing-mileage ---
        mileage = vehicle_info.get("mileage") or pick(dimensions.get("mileage")) or None
        if not mileage:
            m_text = response.css('p.listing-mileage::text').get()
            if m_text:
                m = re.search(r'([\d,]+)', m_text.replace(',', ''))
                if m:
                    try:
                        mileage = int(m.group(1))
                    except Exception:
                        mileage = m.group(1)
        item["mileage"] = mileage

        # --- Price: JSON then DOM ---
        price = vehicle_info.get("salePrice") or pick(dimensions.get("price")) or None
        if not price:
            price_text = response.css('div.price-section  span.primary-price::text').get()
            if price_text:
                m = re.search(r'[\d,]+', price_text.replace(',', ''))
                if m:
                    try:
                        price = int(m.group(0))
                    except Exception:
                        price = price_text.strip()
        item["salePrice"] = price

        # --- Exterior / Interior color: JSON then DOM fallbacks ---
        ext = dimensions.get("extColor") or vehicle_info.get("extColor") or None
        if not ext:
            ext_text = response.css('.basics-section dd:nth-child(2)::text').get()
            ext = ext_text.strip() if ext_text else None
        item["extColor"] = ext

        intc = dimensions.get("intColor") or vehicle_info.get("intColor") or None
        if not intc:
            int_text = response.css('.basics-section dd:nth-child(4)::text').get()
            intc = int_text.strip() if int_text else None
        item["intColor"] = intc

        # --- Transmission: JSON then DOM ---
        trans = dimensions.get("transTypeId") or vehicle_info.get("transTypeId") or None
        if not trans:
            trans_text = response.css('.basics-section dd:nth-child(10)::text').get()
            trans = trans_text.strip() if trans_text else None
        item["transTypeId"] = trans

        # --- VIN: JSON then DOM ---
        vin = vehicle_info.get("vin") or pick(dimensions.get("vin")) or None
        if not vin:
            vin_text = response.css('.basics-section dd:nth-child(14)::text').get()
            vin = vin_text.strip() if vin_text else None
        item["vin"] = vin

        # --- Cylinder count: try JSON then parse the dd:nth-child(12) text ---
        cyl = dimensions.get("cylCntId") or vehicle_info.get("cylCntId") or None
        if not cyl:
            cyl_text = response.css('.basics-section dd:nth-child(12)::text').get()
            if cyl_text:
                cyl_text = cyl_text.strip()
                m = re.search(r'V[-\s]*?(\d{1,2})', cyl_text, re.IGNORECASE)
                if not m:
                    m = re.search(r'(\d{1,2})\s*Cylinder', cyl_text, re.IGNORECASE)
                if not m:
                    m = re.search(r'(\d{1,2})\s*Cyl', cyl_text, re.IGNORECASE)
                if m:
                    try:
                        cyl = int(m.group(1))
                    except Exception:
                        cyl = m.group(1)
        item["cylCntId"] = cyl if cyl is not None else []

        # keep original dd[data-qa] fields
        item["accidents_or_damage"] = qa_text('dd[data-qa="accidents-or-damage-value"]')
        item["num_of_owners"] = qa_text('dd[data-qa="one-owner-value"]')
        item["clean_title"] = qa_text('dd[data-qa="clean-title-value"]')

        # yield final item
        yield item
