#!/usr/bin/env python3
"""
WordPress Blog Recovery Tool

This tool recovers WordPress blog content from Archive.org (Wayback Machine)
and creates a WordPress WXR import file for restoration.
"""

import argparse
import logging
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Set
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from dateutil import parser as date_parser
from waybackpy import WaybackMachineCDXServerAPI


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)


class WordPressPost:
    """Represents a WordPress post or page."""

    def __init__(
        self,
        title: str,
        content: str,
        post_type: str,
        pub_date: datetime,
        link: str,
        post_id: int,
        status: str = "publish"
    ):
        self.title = title
        self.content = content
        self.post_type = post_type  # 'post' or 'page'
        self.pub_date = pub_date
        self.link = link
        self.post_id = post_id
        self.status = status
        self.creator = "admin"
        self.excerpt = ""
        self.categories = []
        self.tags = []


class WaybackScraper:
    """Scrapes WordPress content from Wayback Machine."""

    def __init__(self, domain: str):
        self.domain = domain.strip().lower()
        if self.domain.startswith('http://') or self.domain.startswith('https://'):
            parsed = urlparse(self.domain)
            self.domain = parsed.netloc
        self.base_url = f"https://{self.domain}"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                          'AppleWebKit/537.36 (KHTML, like Gecko) '
                          'Chrome/91.0.4472.124 Safari/537.36'
        })
        self.downloaded_images: Dict[str, str] = {}
        self.post_counter = 1

    def get_latest_snapshot(self, url: str) -> Optional[str]:
        """Get the latest Wayback Machine snapshot URL for a given URL."""
        try:
            logger.info("Searching for snapshots of %s", url)
            cdx_api = WaybackMachineCDXServerAPI(
                url,
                user_agent=self.session.headers['User-Agent']
            )

            # Get the newest snapshot
            try:
                newest = cdx_api.newest()
                snapshot_url = newest.archive_url
                logger.info("Found latest snapshot: %s", snapshot_url)
                return snapshot_url
            except Exception as e:
                logger.warning("No snapshots found for %s: %s", url, e)
                return None

        except Exception as e:
            logger.error("Error accessing Wayback Machine for %s: %s", url, e)
            return None

    def fetch_wayback_content(
        self,
        wayback_url: str,
        is_xml: bool = False
    ) -> Optional[BeautifulSoup]:
        """Fetch and parse content from a Wayback Machine URL."""
        try:
            logger.debug("Fetching %s", wayback_url)
            response = self.session.get(wayback_url, timeout=30)
            response.raise_for_status()
            # Use XML parser for XML documents to avoid warnings
            parser = 'xml' if is_xml else 'lxml'
            return BeautifulSoup(response.content, parser)
        except Exception as e:
            logger.error("Error fetching %s: %s", wayback_url, e)
            return None

    def discover_posts_and_pages(self) -> tuple[Set[str], Set[str]]:
        """Discover all blog posts and pages from the WordPress site."""
        posts = set()
        pages = set()
        all_urls = set()
        sitemap_refs = []
        found_sitemap_urls = False

        # Try to find the main blog page
        main_snapshot = self.get_latest_snapshot(self.base_url)
        if not main_snapshot:
            logger.error("Could not find any snapshots for %s", self.base_url)
            return posts, pages

        soup = self.fetch_wayback_content(main_snapshot)
        if not soup:
            return posts, pages

        # Extract all internal links
        for link in soup.find_all('a', href=True):
            href = link['href']

            # Clean up Wayback Machine URLs
            if 'web.archive.org' in href:
                # Extract the original URL from Wayback URL
                match = re.search(r'https?://web\.archive\.org/web/\d+/(.*)', href)
                if match:
                    href = match.group(1)
                    if not href.startswith('http'):
                        href = 'https://' + href

            # Make relative URLs absolute
            if href.startswith('/'):
                href = urljoin(self.base_url, href)

            # Strip fragment identifiers (#respond, etc.)
            if '#' in href:
                href = href.split('#')[0]

            # Only process URLs from our domain
            if self.domain not in href:
                continue

            all_urls.add(href)

        # Try to find and parse sitemaps
        sitemap_url = f"{self.base_url}/sitemap.xml"
        sitemap_snapshot = self.get_latest_snapshot(sitemap_url)
        if sitemap_snapshot:
            # Use XML parser for sitemap
            sitemap_soup = self.fetch_wayback_content(sitemap_snapshot, is_xml=True)
            if sitemap_soup:
                # Check if this is a sitemap index (Yoast SEO style)
                sitemap_refs = sitemap_soup.find_all('sitemap')
                if sitemap_refs:
                    logger.info("Found sitemap index, parsing sub-sitemaps...")
                    for sitemap_ref in sitemap_refs:
                        loc = sitemap_ref.find('loc')
                        if loc:
                            sub_sitemap_url = loc.get_text().strip()
                            # Check if it's a post or page sitemap
                            if 'post-sitemap' in sub_sitemap_url:
                                post_urls = self._parse_sitemap_for_urls(
                                    sub_sitemap_url
                                )
                                if post_urls:
                                    posts.update(post_urls)
                                    found_sitemap_urls = True
                            elif 'page-sitemap' in sub_sitemap_url:
                                page_urls = self._parse_sitemap_for_urls(
                                    sub_sitemap_url
                                )
                                if page_urls:
                                    pages.update(page_urls)
                                    found_sitemap_urls = True
                else:
                    # Regular sitemap, add all URLs
                    for loc in sitemap_soup.find_all('loc'):
                        url = loc.get_text().strip()
                        # Strip fragment identifiers
                        if '#' in url:
                            url = url.split('#')[0]
                        if self.domain in url:
                            all_urls.add(url)

        # Known page URL patterns (these are definitely pages, not posts)
        known_page_patterns = ['/about/', '/contact/', '/privacy/', '/terms/']

        # Now categorize URLs that weren't in specific sitemaps
        for url in all_urls:
            # Skip .xml files (sitemaps themselves)
            if url.endswith('.xml'):
                continue

            # Skip the base URL
            if url in [self.base_url, self.base_url + '/']:
                continue

            # Skip URLs that should be excluded
            if any(x in url for x in ['wp-content', 'wp-includes', 'feed',
                                      'comment', 'category', 'tag', 'author',
                                      '/page/']):
                continue

            # Skip monthly/yearly archive pages (they're index pages, not content)
            if re.search(r'/\d{4}/\d{2}/?$', url) or re.search(r'/\d{4}/?$', url):
                continue

            # Check if already categorized from sitemaps
            if url in posts or url in pages:
                continue

            # Known page patterns - these are definitely pages
            if any(pattern in url for pattern in known_page_patterns):
                pages.add(url)
            # Blog posts with date patterns in URL
            elif re.search(r'/\d{4}/\d{2}/\d{2}/', url):
                posts.add(url)
            # Or in a /blog/ or /posts/ directory
            elif '/blog/' in url or '/posts/' in url:
                posts.add(url)
            # Default: treat as posts (most blog content is posts, not pages)
            # Only exception: if we successfully loaded URLs from sitemaps
            # and this URL wasn't in any of them, it might be a page
            elif found_sitemap_urls:
                # We have good sitemap data, so unknown URLs might be pages
                pages.add(url)
            else:
                # No good sitemap data, default to posts
                posts.add(url)

        # Crawl monthly archive pages to find more posts
        logger.info("Crawling archive pages to discover more posts...")
        archive_urls = {url for url in all_urls
                        if re.search(r'/\d{4}/\d{2}/?$', url)}

        if archive_urls:
            logger.info("Found %d archive pages to crawl", len(archive_urls))
            total_discovered = 0
            for archive_url in sorted(archive_urls):
                discovered_posts = self._crawl_archive_page(archive_url)
                if discovered_posts:
                    new_posts = discovered_posts - posts
                    posts.update(discovered_posts)
                    total_discovered += len(new_posts)
                    logger.info(
                        "Found %d new posts in %s",
                        len(new_posts),
                        archive_url
                    )
            logger.info(
                "Total posts discovered from archives: %d",
                total_discovered
            )

        logger.info(
            "Discovered %d potential posts and %d potential pages",
            len(posts), len(pages)
        )
        return posts, pages

    def _crawl_archive_page(self, archive_url: str) -> Set[str]:
        """Crawl a monthly archive page to find post URLs."""
        post_urls = set()
        snapshot = self.get_latest_snapshot(archive_url)
        if not snapshot:
            logger.debug("No snapshot found for archive: %s", archive_url)
            return post_urls

        soup = self.fetch_wayback_content(snapshot)
        if not soup:
            logger.debug("Could not fetch content for archive: %s", archive_url)
            return post_urls

        # Look for post links in the archive page
        # Archives typically list posts with title links
        for link in soup.find_all('a', href=True):
            href = link['href']

            # Clean up Wayback Machine URLs
            if 'web.archive.org' in href:
                match = re.search(r'https?://web\.archive\.org/web/\d+/(.*)', href)
                if match:
                    href = match.group(1)
                    if not href.startswith('http'):
                        href = 'https://' + href

            # Make relative URLs absolute
            if href.startswith('/'):
                href = urljoin(self.base_url, href)

            # Strip fragment identifiers
            if '#' in href:
                href = href.split('#')[0]

            # Only process URLs from our domain
            if self.domain not in href:
                continue

            # Skip the base URL
            base_urls = [self.base_url, self.base_url + '/',
                         'http://' + self.domain, 'http://' + self.domain + '/',
                         'https://' + self.domain, 'https://' + self.domain + '/']
            if href in base_urls:
                continue

            # Skip archive pages themselves and navigation
            if (re.search(r'/\d{4}/\d{2}/?$', href) or
                    re.search(r'/\d{4}/?$', href)):
                continue

            # Skip non-content URLs
            skip_patterns = ['wp-content', 'wp-includes', 'feed', 'comment',
                             'category', 'tag', 'author', '/page/', '.xml',
                             'wp-login', 'wp-admin']
            if any(x in href for x in skip_patterns):
                continue

            # Skip known page patterns
            known_page_patterns = ['/about/', '/contact/', '/privacy/',
                                   '/terms/', '/disclaimer/']
            if any(pattern in href for pattern in known_page_patterns):
                continue

            # If we got here, it's likely a post from the archive
            # Most archive pages list posts by title, and these are the links we want
            post_urls.add(href)

        logger.debug("Extracted %d potential post URLs from %s",
                     len(post_urls), archive_url)
        return post_urls

    def _parse_sitemap_for_urls(self, sitemap_url: str) -> Set[str]:
        """Parse a sitemap and return all URLs found."""
        urls = set()
        snapshot = self.get_latest_snapshot(sitemap_url)
        if snapshot:
            soup = self.fetch_wayback_content(snapshot, is_xml=True)
            if soup:
                for loc in soup.find_all('loc'):
                    url = loc.get_text().strip()
                    # Strip fragment identifiers
                    if '#' in url:
                        url = url.split('#')[0]
                    # Skip .xml files
                    if not url.endswith('.xml'):
                        urls.add(url)
                logger.info("Found %d URLs in %s", len(urls), sitemap_url)
        return urls

    def extract_post_content(self, url: str, post_type: str = 'post') -> Optional[WordPressPost]:
        """Extract post/page content from a URL."""
        snapshot_url = self.get_latest_snapshot(url)
        if not snapshot_url:
            return None

        soup = self.fetch_wayback_content(snapshot_url)
        if not soup:
            return None

        try:
            # Try to find the post title
            title = None
            for selector in ['h1.entry-title', 'h1.post-title', 'h1', 'title']:
                title_elem = soup.select_one(selector)
                if title_elem:
                    title = title_elem.get_text().strip()
                    break

            if not title:
                title = "Untitled"

            # Filter out archive pages and other non-content pages
            skip_patterns = [
                'Monthly Archives:',
                'Yearly Archives:',
                'Category Archives:',
                'Tag Archives:',
                'Author Archives:',
                'Search Results',
                'Page not found',
                '404'
            ]
            if any(pattern in title for pattern in skip_patterns):
                logger.debug("Skipping archive/index page: %s", title)
                return None

            # Try to find the post content
            content = None
            for selector in [
                '.entry-content', '.post-content', '.content',
                'article', '.post', 'main'
            ]:
                content_elem = soup.select_one(selector)
                if content_elem:
                    # Download images and update src
                    for img in content_elem.find_all('img'):
                        img_src = img.get('src', '')
                        if img_src:
                            new_src = self.download_image(img_src, snapshot_url)
                            if new_src:
                                img['src'] = new_src

                    content = str(content_elem)
                    break

            if not content:
                content = ""

            # Try to find publication date
            pub_date = datetime.now()
            for selector in ['time', '.entry-date', '.post-date', '.published']:
                date_elem = soup.select_one(selector)
                if date_elem:
                    date_str = date_elem.get('datetime') or date_elem.get_text()
                    try:
                        pub_date = date_parser.parse(date_str)
                        break
                    except Exception:
                        pass

            # If no date found, try to extract from URL
            if not pub_date or pub_date == datetime.now():
                date_match = re.search(r'/(\d{4})/(\d{2})/(\d{2})/', url)
                if date_match:
                    try:
                        pub_date = datetime(
                            int(date_match.group(1)),
                            int(date_match.group(2)),
                            int(date_match.group(3))
                        )
                    except Exception:
                        pass

            post = WordPressPost(
                title=title,
                content=content,
                post_type=post_type,
                pub_date=pub_date,
                link=url,
                post_id=self.post_counter
            )

            self.post_counter += 1

            # Try to extract categories and tags
            for cat_elem in soup.select('.category, .cat-links a'):
                cat_text = cat_elem.get_text().strip()
                if cat_text and cat_text not in post.categories:
                    post.categories.append(cat_text)

            for tag_elem in soup.select('.tag, .tag-links a, .tags a'):
                tag_text = tag_elem.get_text().strip()
                if tag_text and tag_text not in post.tags:
                    post.tags.append(tag_text)

            return post

        except Exception as e:
            logger.error("Error extracting content from %s: %s", url, e)
            return None

    def download_image(self, img_url: str, page_url: str) -> Optional[str]:
        """Download an image and return the local path."""
        try:
            # Handle relative URLs
            if img_url.startswith('/'):
                # Extract base URL from Wayback URL
                if 'web.archive.org' in page_url:
                    match = re.search(r'(https?://web\.archive\.org/web/\d+/)(.*)', page_url)
                    if match:
                        wayback_prefix = match.group(1)
                        img_url = wayback_prefix + self.base_url + img_url
                else:
                    img_url = urljoin(self.base_url, img_url)

            # If it's already a Wayback URL, use it directly
            if 'web.archive.org' not in img_url:
                # Try to get it from Wayback Machine
                snapshot = self.get_latest_snapshot(img_url)
                if snapshot:
                    img_url = snapshot
                else:
                    return None

            # Check if already downloaded
            if img_url in self.downloaded_images:
                return self.downloaded_images[img_url]

            # Create downloads directory
            downloads_dir = Path('downloads')
            downloads_dir.mkdir(exist_ok=True)

            # Generate filename
            parsed = urlparse(img_url)
            filename = os.path.basename(parsed.path)
            if not filename or filename == '/':
                filename = f"image_{len(self.downloaded_images)}.jpg"

            # Sanitize filename
            filename = re.sub(r'[^\w\-_\.]', '_', filename)
            local_path = downloads_dir / filename

            # Download the image
            response = self.session.get(img_url, timeout=30)
            response.raise_for_status()

            with open(local_path, 'wb') as f:
                f.write(response.content)

            logger.info("Downloaded image: %s", filename)
            self.downloaded_images[img_url] = str(local_path)
            return str(local_path)

        except Exception as e:
            logger.warning("Failed to download image %s: %s", img_url, e)
            return None


class WXRExporter:
    """Exports WordPress posts to WXR (WordPress eXtended RSS) format."""

    def __init__(self, site_url: str, site_title: str):
        self.site_url = site_url
        self.site_title = site_title
        self.posts: List[WordPressPost] = []

    def add_post(self, post: WordPressPost):
        """Add a post to the export."""
        self.posts.append(post)

    def escape_xml(self, text: str) -> str:
        """Escape text for XML."""
        if not text:
            return ""
        return (text
                .replace('&', '&amp;')
                .replace('<', '&lt;')
                .replace('>', '&gt;')
                .replace('"', '&quot;')
                .replace("'", '&apos;'))

    def generate_wxr(self) -> str:
        """Generate WXR XML content."""
        xml_parts = []

        # XML header
        xml_parts.append('<?xml version="1.0" encoding="UTF-8" ?>')
        xml_parts.append('<!-- This is a WordPress eXtended RSS file generated by WordPress Recovery Tool -->')
        xml_parts.append('<!-- It contains information about your site\'s posts, pages, and other content. -->')
        xml_parts.append('')

        # RSS opening
        xml_parts.append('<rss version="2.0"')
        xml_parts.append('    xmlns:excerpt="http://wordpress.org/export/1.2/excerpt/"')
        xml_parts.append('    xmlns:content="http://purl.org/rss/1.0/modules/content/"')
        xml_parts.append('    xmlns:wfw="http://wellformedweb.org/CommentAPI/"')
        xml_parts.append('    xmlns:dc="http://purl.org/dc/elements/1.1/"')
        xml_parts.append('    xmlns:wp="http://wordpress.org/export/1.2/">')
        xml_parts.append('')

        # Channel opening
        xml_parts.append('<channel>')
        xml_parts.append(f'    <title>{self.escape_xml(self.site_title)}</title>')
        xml_parts.append(f'    <link>{self.escape_xml(self.site_url)}</link>')
        xml_parts.append('    <description>Recovered from Archive.org</description>')
        xml_parts.append(f'    <pubDate>{datetime.now().strftime("%a, %d %b %Y %H:%M:%S +0000")}</pubDate>')
        xml_parts.append('    <language>en-US</language>')
        xml_parts.append('    <wp:wxr_version>1.2</wp:wxr_version>')
        xml_parts.append(f'    <wp:base_site_url>{self.escape_xml(self.site_url)}</wp:base_site_url>')
        xml_parts.append(f'    <wp:base_blog_url>{self.escape_xml(self.site_url)}</wp:base_blog_url>')
        xml_parts.append('')

        # Add posts and pages
        for post in self.posts:
            xml_parts.append('    <item>')
            xml_parts.append(f'        <title>{self.escape_xml(post.title)}</title>')
            xml_parts.append(f'        <link>{self.escape_xml(post.link)}</link>')
            pub_date_str = post.pub_date.strftime("%a, %d %b %Y %H:%M:%S +0000")
            xml_parts.append(f'        <pubDate>{pub_date_str}</pubDate>')
            xml_parts.append(
                f'        <dc:creator><![CDATA[{post.creator}]]></dc:creator>'
            )
            xml_parts.append(
                '        <guid isPermaLink="false">' +
                self.escape_xml(post.link) + '</guid>'
            )
            xml_parts.append('        <description></description>')
            xml_parts.append(
                f'        <content:encoded><![CDATA[{post.content}]]>'
                '</content:encoded>'
            )
            xml_parts.append(
                f'        <excerpt:encoded><![CDATA[{post.excerpt}]]>'
                '</excerpt:encoded>'
            )
            xml_parts.append(f'        <wp:post_id>{post.post_id}</wp:post_id>')
            post_date = post.pub_date.strftime("%Y-%m-%d %H:%M:%S")
            xml_parts.append(f'        <wp:post_date>{post_date}</wp:post_date>')
            xml_parts.append(
                f'        <wp:post_date_gmt>{post_date}</wp:post_date_gmt>'
            )
            xml_parts.append('        <wp:comment_status>open</wp:comment_status>')
            xml_parts.append('        <wp:ping_status>open</wp:ping_status>')
            post_name = self.escape_xml(post.link.rstrip("/").split("/")[-1])
            xml_parts.append(f'        <wp:post_name>{post_name}</wp:post_name>')
            xml_parts.append(f'        <wp:status>{post.status}</wp:status>')
            xml_parts.append('        <wp:post_parent>0</wp:post_parent>')
            xml_parts.append('        <wp:menu_order>0</wp:menu_order>')
            xml_parts.append(f'        <wp:post_type>{post.post_type}</wp:post_type>')
            xml_parts.append('        <wp:post_password></wp:post_password>')
            xml_parts.append('        <wp:is_sticky>0</wp:is_sticky>')

            # Add categories
            for category in post.categories:
                cat_nicename = self.escape_xml(
                    category.lower().replace(" ", "-")
                )
                xml_parts.append(
                    f'        <category domain="category" '
                    f'nicename="{cat_nicename}">'
                )
                xml_parts.append(f'            <![CDATA[{category}]]>')
                xml_parts.append('        </category>')

            # Add tags
            for tag in post.tags:
                tag_nicename = self.escape_xml(tag.lower().replace(" ", "-"))
                xml_parts.append(
                    f'        <category domain="post_tag" '
                    f'nicename="{tag_nicename}">'
                )
                xml_parts.append(f'            <![CDATA[{tag}]]>')
                xml_parts.append('        </category>')

            xml_parts.append('    </item>')
            xml_parts.append('')

        # Close channel and RSS
        xml_parts.append('</channel>')
        xml_parts.append('</rss>')

        return '\n'.join(xml_parts)

    def save_to_file(self, filename: str):
        """Save WXR content to a file."""
        xml_content = self.generate_wxr()
        with open(filename, 'w', encoding='utf-8') as f:
            f.write(xml_content)
        logger.info("Saved WXR export to %s", filename)


def main():
    """Main entry point for the application."""
    parser = argparse.ArgumentParser(
        description='WordPress Blog Recovery Tool - Recover blog content from Archive.org',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
This tool helps you recover lost WordPress blog content from Archive.org's
Wayback Machine. It searches for the latest archived version of your blog,
scrapes all posts and pages, downloads associated images, and creates a
WordPress WXR import file that you can use to restore your content.

Example usage:
    python recover_posts.py --domain myblog.com

The tool will create:
    - A WXR file (myblog.com.wxr) that you can import into WordPress
    - A downloads/ directory containing all recovered images

To import into WordPress:
    1. Log in to your WordPress admin panel
    2. Go to Tools > Import
    3. Choose "WordPress" and install the importer if needed
    4. Upload the generated WXR file
    5. Follow the import wizard to complete the process
        """
    )

    parser.add_argument(
        '--domain',
        type=str,
        help='The domain name of the WordPress blog to recover (e.g., myblog.com)'
    )

    parser.add_argument(
        '--verbose',
        action='store_true',
        help='Enable verbose logging'
    )

    args = parser.parse_args()

    # If no arguments provided, show help
    if len(sys.argv) == 1:
        parser.print_help()
        sys.exit(0)

    # Check if domain is provided
    if not args.domain:
        parser.error('--domain is required')

    # Set logging level
    if args.verbose:
        logger.setLevel(logging.DEBUG)

    try:
        logger.info("Starting recovery process for domain: %s", args.domain)
        logger.info("=" * 60)

        # Initialize scraper
        scraper = WaybackScraper(args.domain)

        # Discover posts and pages
        logger.info("Step 1: Discovering posts and pages...")
        posts_urls, pages_urls = scraper.discover_posts_and_pages()

        if not posts_urls and not pages_urls:
            logger.error(
                "No posts or pages found. The site may not be archived "
                "or may not be a WordPress site."
            )
            sys.exit(1)

        # Initialize exporter
        exporter = WXRExporter(
            site_url=scraper.base_url,
            site_title=args.domain
        )

        # Scrape posts
        logger.info("\nStep 2: Scraping %d blog posts...", len(posts_urls))
        for i, url in enumerate(posts_urls, 1):
            logger.info("Processing post %d/%d: %s", i, len(posts_urls), url)
            post = scraper.extract_post_content(url, post_type='post')
            if post:
                exporter.add_post(post)
                logger.info("✓ Recovered: %s", post.title)
            else:
                logger.warning("✗ Failed to recover: %s", url)

        # Scrape pages
        logger.info("\nStep 3: Scraping %d pages...", len(pages_urls))
        for i, url in enumerate(pages_urls, 1):
            logger.info("Processing page %d/%d: %s", i, len(pages_urls), url)
            page = scraper.extract_post_content(url, post_type='page')
            if page:
                exporter.add_post(page)
                logger.info("✓ Recovered: %s", page.title)
            else:
                logger.warning("✗ Failed to recover: %s", url)

        # Generate and save WXR file
        logger.info("\nStep 4: Generating WordPress import file...")
        output_filename = f"{args.domain.replace('.', '_')}.wxr"
        exporter.save_to_file(output_filename)

        # Summary
        logger.info("\n%s", "=" * 60)
        logger.info("Recovery complete!")
        total_posts = len([p for p in exporter.posts if p.post_type == 'post'])
        total_pages = len([p for p in exporter.posts if p.post_type == 'page'])
        logger.info("Total posts recovered: %d", total_posts)
        logger.info("Total pages recovered: %d", total_pages)
        logger.info("Total images downloaded: %d", len(scraper.downloaded_images))

        if total_posts == 0 and total_pages == 0:
            logger.warning("\n⚠️  No content could be recovered!")
            logger.warning(
                "\nThis usually means the Wayback Machine only archived the "
                "homepage, not individual posts."
            )
            logger.warning(
                "To check what's available, run: "
                "python check_archives.py %s", args.domain
            )
            logger.warning(
                "\nPossible reasons:"
            )
            logger.warning("  - The site was only recently archived")
            logger.warning("  - Archive.org did a shallow crawl (homepage only)")
            logger.warning("  - Individual post URLs were not captured")
            logger.warning(
                "  - The URLs found don't have archived versions"
            )
        else:
            logger.info("\nWordPress import file: %s", output_filename)
            logger.info("Images directory: downloads/")
            logger.info("\nTo import into WordPress:")
            logger.info("  1. Go to Tools > Import in WordPress admin")
            logger.info("  2. Choose 'WordPress' and install the importer")
            logger.info("  3. Upload %s", output_filename)
            logger.info(
                "  4. Upload images from downloads/ directory to your media library"
            )
        logger.info("=" * 60)

    except KeyboardInterrupt:
        logger.info("\n\nRecovery interrupted by user.")
        sys.exit(1)
    except Exception as e:
        logger.error("\nAn error occurred: %s", e, exc_info=args.verbose)
        sys.exit(1)


if __name__ == '__main__':
    main()
