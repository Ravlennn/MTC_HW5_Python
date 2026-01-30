import scrapy
import json
from scrapy.crawler import CrawlerProcess


class WikiMovieSpider(scrapy.Spider):
    name = 'wiki_films'
    start_urls = [
        'https://ru.wikipedia.org/wiki/Категория:Фильмы_по_алфавиту'
    ]

    custom_settings = {
        'FEEDS': {
            'movies_with_ratings.csv': {
                'format': 'csv',
                'encoding': 'utf-8',
                'overwrite': True,
            },
        },
        'DOWNLOAD_DELAY': 1,
        'USER_AGENT': (
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
            'AppleWebKit/537.36 (KHTML, like Gecko) '
            'Chrome/115.0.0.0 Safari/537.36'
        ),
        'HTTPERROR_ALLOWED_CODES': [403, 404],
        'ROBOTSTXT_OBEY': False,
    }

    def parse(self, response):
        movie_links = response.css('#mw-pages .mw-category li a::attr(href)').getall()
        for href in movie_links:
            yield response.follow(href, callback=self.parse_movie)

        next_page = response.xpath(
            '//a[contains(text(), "Следующая страница")]/@href'
        ).get()
        if next_page:
            yield response.follow(next_page, callback=self.parse)

    def parse_movie(self, response):
        title = ''.join(response.css('h1#firstHeading *::text').getall()).strip()
        self.logger.info("TITLE PARSED: %r FROM %s", title, response.url)

        item = {
            'title': title,
            'genre': None,
            'director': None,
            'country': None,
            'year': None,
            'imdb_rating': 'N/A',
        }

        for row in response.css('table.infobox tr'):
            header = ''.join(row.css('th *::text').getall()).strip().lower()
            if not header:
                continue
    
            value_parts = []
            for t in row.css('td *::text').getall():
                t = t.strip()
                if (len(t) < 2 or 
                    t.startswith('.mw-parser-output') or 
                    t.startswith('[') or 
                    t in ('вд', '1', '2', '3')):
                    continue
                value_parts.append(t)
    
            if not value_parts:
                continue
            value = ', '.join(value_parts)

            if 'жанр' in header:
                item['genre'] = value
            elif 'режисс' in header:
                item['director'] = value
            elif any(keyword in header for keyword in ['страна', 'страны', 'производство']):
                item['country'] = value
            elif 'год' in header:
                item['year'] = value
                
        imdb_url = response.xpath(
            '//a[contains(@href, "imdb.com/title/tt")]/@href'
        ).get()

        if imdb_url:
            req = scrapy.Request(imdb_url, callback=self.parse_imdb)
            req.meta['item'] = item
            yield req
        else:
            self.logger.info("YIELD W/O IMDB: %r", item)
            yield item

    def parse_imdb(self, response):
        item = response.meta['item']

        if response.status != 200:
            item['imdb_rating'] = f'Error: {response.status}'
            self.logger.info("IMDB ERROR %s: %s", response.url, response.status)
            yield item
            return

        try:
            json_ld_text = response.xpath(
                '//script[@type="application/ld+json"]/text()'
            ).get()
            if json_ld_text:
                data = json.loads(json_ld_text)
                agg = data.get('aggregateRating') or {}
                rating = agg.get('ratingValue')
                if rating:
                    item['imdb_rating'] = rating
                else:
                    item['imdb_rating'] = 'No rating'
            else:
                item['imdb_rating'] = 'No JSON-LD'
        except Exception as e:
            item['imdb_rating'] = f'Parse error: {e!s}'

        self.logger.info("FINAL ITEM: %r", item)
        yield item


if __name__ == '__main__':
    process = CrawlerProcess()
    process.crawl(WikiMovieSpider)
    process.start()
