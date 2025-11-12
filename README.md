# WordPress Blog Recovery Tool

A Python application that recovers lost WordPress blog content from Archive.org's Wayback Machine. This tool helps you restore blog posts, pages, and images from archived versions of your website.

## Purpose

This tool was created to help recover WordPress blogs from websites that have been lost due to server failures, lack of backups, or other disasters. It searches Archive.org for archived versions of your blog, extracts all posts and pages, downloads associated images, and creates a WordPress WXR (WordPress eXtended RSS) import file that you can use to restore your content to a new WordPress installation.

## Features

- Automatically discovers blog posts and pages from archived WordPress sites
- Extracts post titles, content, publication dates, categories, and tags
- Downloads and saves all images from blog posts
- Generates a WordPress WXR import file compatible with WordPress import tools
- Handles both posts and pages (different content types in WordPress)
- Provides verbose logging option for debugging
- Robust error handling for network issues and missing content

## Requirements

- Python 3.7 or higher
- Internet connection (to access Archive.org)
- A domain name that was previously archived on Archive.org

## Installation

1. Clone or navigate to this repository:
```bash
cd recover_posts
```

2. Create and activate the virtual environment:
```bash
# The virtual environment is already created
source venv/bin/activate
```

3. Install dependencies (if not already installed):
```bash
pip install -r requirements.txt
```

## Usage

### Basic Usage

To recover a WordPress blog, run the script with the `--domain` parameter:

```bash
python recover_posts.py --domain yourblog.com
```

Replace `yourblog.com` with your actual domain name (without http:// or https://).

### Verbose Mode

For detailed logging output, use the `--verbose` flag:

```bash
python recover_posts.py --domain yourblog.com --verbose
```

### Help

To see all available options:

```bash
python recover_posts.py --help
```

Or simply run without parameters:

```bash
python recover_posts.py
```

## Checking What's Available First

Before attempting a full recovery, you can check what Archive.org has archived for your domain:

```bash
python check_archives.py yourdomain.com
```

This will show you:
- How many snapshots exist
- The date range of archives
- Whether individual post pages were archived (not just the homepage)

**Important**: If only the homepage was archived, individual posts cannot be recovered. This is common with recently archived or shallowly-crawled sites.

## Output

The tool creates two main outputs:

1. **WXR Import File**: A file named `yourdomain_com.wxr` containing all your blog posts and pages in WordPress import format
2. **Downloads Directory**: A `downloads/` folder containing all images extracted from your blog posts

## Importing into WordPress

After running the recovery tool, follow these steps to import your content into WordPress:

1. Log in to your WordPress admin panel
2. Navigate to **Tools > Import**
3. Click on **WordPress** and install the WordPress Importer if you haven't already
4. Click **Choose File** and select the generated `.wxr` file
5. Click **Upload file and import**
6. Follow the import wizard to complete the process
7. After importing posts, manually upload images from the `downloads/` directory to your WordPress media library

## How It Works

1. **Discovery**: The tool connects to Archive.org's Wayback Machine API to find the latest archived version of your website
2. **Extraction**: It crawls the archived site to discover all blog posts and pages
3. **Scraping**: For each post/page, it extracts:
   - Title
   - Content (HTML)
   - Publication date
   - Categories and tags (if available)
   - Images
4. **Image Download**: All images referenced in posts are downloaded and saved locally
5. **WXR Generation**: All content is formatted into a WordPress WXR file that can be imported into any WordPress site

## Limitations

- The quality of the recovery depends on what was archived by Archive.org
- Some content might be missing if it wasn't archived
- Images that weren't archived cannot be recovered
- Comments are not recovered (only posts and pages)
- The tool works best with standard WordPress themes and URL structures

## Code Quality

This project maintains high code quality standards:
- **Pylint Score**: 10.00/10
- **Flake8**: No violations
- Comprehensive error handling
- Type hints for better code clarity
- Detailed logging for debugging

## Troubleshooting

### No posts or pages found

- Verify that your domain was actually archived by Archive.org
- Try visiting `https://web.archive.org/web/*/yourdomain.com` to see if archives exist
- Your site might not have been archived, or the URL structure might be different

### Network errors

- Check your internet connection
- Archive.org might be temporarily unavailable - try again later
- Use `--verbose` to see detailed error messages

### Images not downloading

- Images might not have been archived
- The tool will continue processing even if some images fail
- Check the logs to see which images failed

## Development

### Project Structure

```
recover_posts/
├── recover_posts.py      # Main application
├── requirements.txt      # Python dependencies
├── .gitignore           # Git ignore rules
├── .pylintrc            # Pylint configuration
├── venv/                # Virtual environment
└── README.md            # This file
```

### Running Tests

To verify code quality:

```bash
# Run pylint
source venv/bin/activate
pylint recover_posts.py

# Run flake8
flake8 recover_posts.py --max-line-length=120
```

## License

This tool is provided as-is for personal use in recovering lost blog content.

## Contributing

Feel free to submit issues or pull requests if you find bugs or have suggestions for improvements.

## Support

If you encounter any issues:
1. Run with `--verbose` flag to see detailed logs
2. Check that your domain is actually archived on Archive.org
3. Verify your internet connection is stable

## Acknowledgments

- Archive.org for providing the Wayback Machine service
- The WordPress community for the WXR import format specification
