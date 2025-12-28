# Cars.com Web Scraper

A Scrapy-based web scraper for extracting vehicle data from Cars.com.

## Overview

This project scrapes used car listings from Cars.com based on search parameters like make, model, year range, and zip code. It extracts comprehensive vehicle information including price, mileage, specifications, and VIN.

## Project Structure

```
cars/
├── spiders/
│   └── car.py              # Main spider implementation
├── items.py                # Item definitions
├── pipelines.py            # Data processing pipelines
├── settings.py             # Scrapy settings
├── middlewares.py          # Custom middlewares
└── __init__.py
├── car.json                # Configuration file (search parameters)
├── cars.csv                # Output file with scraped data
├── runner.bat              # Batch script to run the scraper
└── scrapy.cfg              # Scrapy configuration
```

## Configuration

Edit `car.json` to define your search parameters:

```json
{
  "zip": "90210",
  "searches": [
    {
      "make": "Toyota",
      "models": ["Camry", "Corolla"],
      "startYear": 2015,
      "endYear": 2024
    },
    {
      "make": "Honda",
      "models": ["Civic", "Accord"],
      "startYear": 2018,
      "endYear": 2024
    }
  ]
}
```

### Configuration Fields

- **zip**: ZIP code for location-based search
- **searches**: Array of search queries
  - **make**: Vehicle manufacturer (e.g., "Toyota", "Honda")
  - **models**: List of model names to search for
  - **startYear**: Minimum year (optional)
  - **endYear**: Maximum year (optional)

## Running the Scraper

### Quick Start

```bash
runner.bat
```

Or manually:

```bash
scrapy crawl car -o cars.csv
```

## Extracted Data

The scraper extracts the following information for each vehicle:

- **url**: Vehicle listing URL
- **year**: Model year
- **make**: Manufacturer
- **model**: Model name
- **trim**: Trim level
- **salePrice**: List price
- **mileage**: Odometer reading
- **extColor**: Exterior color
- **intColor**: Interior color
- **vin**: Vehicle Identification Number
- **transTypeId**: Transmission type
- **cylCntId**: Engine cylinder count
- **accidents_or_damage**: Accident/damage history
- **num_of_owners**: Number of previous owners
- **clean_title**: Title status

## Features

- **Pagination Support**: Automatically navigates through search results (max 250 pages per search)
- **Deduplication**: Prevents re-processing of already-seen detail pages and search pages
- **Smart Data Extraction**: Prioritizes JSON data from page scripts, falls back to DOM parsing
- **Error Handling**: Gracefully handles missing data and parsing errors
- **Browser Headers**: Includes realistic browser headers to avoid detection
- **Logging**: Detailed logging of scraping progress and issues

## Data Extraction Strategy

The spider uses a two-tier approach for data extraction:

1. **Primary**: Parses JSON data from the `CarsWeb.ListingController.show` script
2. **Fallback**: Uses CSS selectors to extract data from HTML elements if JSON parsing fails

This ensures robust data collection even if the page structure changes.

## Safety Features

- Prevents infinite loops with duplicate URL detection
- Safety limit on pages per search (configurable)
- Redirect detection to stop pagination at loops
- Skips already-processed listings
- Rate limiting through Scrapy's built-in request queuing

## Requirements

- Python 3.x
- Scrapy
- Other dependencies in `requirements.txt` (if present)

## Installation

```bash
pip install scrapy
```

## Notes

- The scraper includes realistic browser headers but respects the site's robots.txt as configured
- Data is output to `cars.csv` by default
- Adjust `max_pages_per_search` in `car.py` for more/fewer results per search
- Large searches may take considerable time to complete

## License

This project is for educational and personal use only.
