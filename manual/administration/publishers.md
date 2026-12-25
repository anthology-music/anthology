# Publishers

Arrangements and medleys for wind bands often appear only in their publishers' catalogues. Register a publisher so that Anthology can read facts such as arranger, instrumentation, grade, duration and order number from its website, or from a [list you import](#publishers-with-a-catalogue-file). Only admins manage publishers, under **Settings › Publishers**.

Active publishers are searched for the works of your library: once a day for arrangements, medleys, adaptations and works with an arranger (at most 200 works per publisher and day, each again after 90 days; a catalogue file has no limit), and for one work when an editor or admin starts **Search publishers** on [its page](../guide/works#searching-publishers).

## Your responsibility

You, as the operator, are responsible for following each publisher's terms of use. Read them before you activate a publisher, and only activate it if they allow automated metadata queries.

Anthology follows each website's `robots.txt` and your number of requests per minute, reads only web pages and JSON, stores pages for 30 days, and pauses when a website says it is overloaded. It identifies itself as Anthology.

## Adding a publisher

Choose **Add publisher** and enter the name, the country if you like, the website, the **Requests per minute** (6 is a considerate default) and the **Adapter**:

| Adapter | For | You configure |
|---|---|---|
| **Structured data** | websites that describe their products with schema.org data | the **Search URL** |
| **HTML selectors** | all other websites | the **Search URL** and CSS selectors for the results and their fields |
| **Catalogue file** | a list in a file, without querying anything | see [below](#publishers-with-a-catalogue-file) |

In the **Search URL**, `{query}` stands for the search term. Open the search on the publisher's website, search for something and copy the address, then replace your word with `{query}`.

<Screenshot name="publisher" alt="A publisher with its configuration" />

With **HTML selectors**, **One result** selects each entry of the result list; the other selectors apply within it. **Title** is required. A selector reads the text of an element; add `@attribute` to read an attribute instead. **Product link** reads the address of a link by itself. The **Product page: …** selectors fill in what the result list does not show.

## Testing and activating

1. Under **Test search**, enter the title of a work that the publisher sells, and a person if you like, then choose **Start test search**. It reads at most three product pages and keeps the number of requests per minute, so it can take a while. It ends after ten minutes at the latest.
2. Check the hits and their fields. **Requests** lists the addresses that were asked and whether `robots.txt` allowed them.
3. Confirm that the terms of use allow automated metadata queries, and choose **Activate**.

<Screenshot name="publisher-test" alt="The hits of a test search" />

Activation needs a successful test search with the saved configuration. A change of the website, the adapter or its configuration deactivates the publisher until you have tested it again; a website on another host also needs the confirmation again. **Deactivate** switches a publisher off without losing anything.

Renaming a publisher renames it at its editions. **Delete** keeps the editions of works, with the publisher's name, and closes its open suggestions in the review list; if you register the publisher again, it takes the editions over at the next search.

If the adapter of a publisher is no longer installed, the publisher shows as **Unavailable**.

## Publishers with a catalogue file

Not every publisher has a website you can query, and your band may have its own list of the sheet music in the cupboard. For both, choose the adapter **Catalogue file**: the products come from a CSV or Excel (`.xlsx`) file that you import. Such a publisher needs no website and no confirmation of terms of use, and Anthology never contacts it, also if you enter a website.

1. Choose **Add publisher**, enter the name, choose the adapter **Catalogue file** and **Save**.
2. Under **Catalogue**, choose **Import a file**.
3. Check the **Heading row** and which column belongs to which field. Anthology suggests both from the headings and shows the first rows. Choose the **Sheet** first if the file has several. Only the **Title** is required. If no heading row is recognised, choose it yourself (one of the first 20 rows); if the file has none, add one to it and upload it again.
4. Choose **Import**. The import runs in the background. Afterwards the section shows the file, the number of products, the date, and which rows were not taken over and why.
5. Run a **Test search** and choose **Activate**. The works of your library are searched in the file right away, and again after every import and once a day, without a limit per day.

<Screenshot name="publisher-catalogue-import" alt="The first rows of a file and the columns assigned to the fields" />

<Screenshot name="publisher-catalogue" alt="The catalogue of a publisher with a file" />

### What the file may contain

One product per row. Anthology knows the columns title, composer, arranger, original title, instrumentation, grade, duration, order number, ISMN, ISWC and product link, under German or English headings. Several composers or arrangers in one cell are separated by `;`, `/`, `&` or a line break, not by a comma. A product link is shown only if it leads to the website of the publisher. A row without a title is left out, and so is a row that repeats the order number, ISMN, title and persons of another.

CSV files can use `;`, `,` or a tab as separator, in UTF-8, UTF-16 or Windows-1252. Formulas in Excel files are not calculated; the stored value is read. A file may have at most 20 MB (200 MB unpacked), 100,000 rows and 100 columns. PDF files and the old `.xls` format cannot be imported.

### A newer file

A new file replaces the catalogue as a whole. Until the import is complete, the previous one is searched; if it fails or is cancelled, the previous one stays. Anthology remembers your assignment of columns. If you assign them differently, the publisher is inactive until a new test search succeeds.

After an import, open and deferred suggestions of the publisher are closed, and the works are searched again, so that suggestions and editions show the values of the new file. What you rejected stays rejected, and editions stay, also if the file no longer contains them. The same happens to suggestions when you change the website of such a publisher, because they hold a link.

## Publisher profiles

Somebody who has set up a publisher once can share the result as a **profile**: a small JSON file with the name, country, website, adapter, its configuration and the requests per minute. With a profile you do not need to know any CSS selectors.

Choose **Import a profile** and then a **Profile file**, or enter the **Address of the profile** and choose **Read profile**. The profile fills the form of a new publisher. Check the values, above all the website, because Anthology sends its requests there; change what you want and choose **Save**. A profile does not activate anything: test the publisher and confirm its terms of use as described above. Anthology tells you if another publisher already uses the same profile or name.

<Screenshot name="publisher-import" alt="The form of a new publisher, filled from a profile" />

An address must be `https`. Internal hosts are only read if you allow them in `ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS`, see [Configuration](./configuration); only for those is `http` accepted. An address may contain an access token: administrators see it with the publisher, and it is not written to logs.

### Newer versions

A publisher remembers its profile and version. Anthology never looks for newer versions by itself. Under **Profile**, choose **Look for a newer version** (if the profile came from an address) or **Open a newer file**. You then see every value the newer version changes, with the current and the new one, and choose which to take. A value you changed yourself too is marked as a **Conflict** and stays unless you choose the new one.

<Screenshot name="publisher-update" alt="The changes of a newer version of a profile" />

**Apply** changes all chosen values or none. A change of the website, the adapter or its configuration deactivates the publisher until a new test search succeeds. A value you do not take counts as your own change from then on. **Remove profile** keeps the publisher as it is; after that no newer version can be looked for.

### The profile format

A profile is a JSON document of at most 64 KB:

```json
{
  "format": 1,
  "id": "example-music",
  "version": 3,
  "name": "Example Music",
  "country": "CH",
  "website": "https://example.com/",
  "adapter_type": "html_selectors",
  "adapter_config": {
    "search_url": "https://example.com/search?q={query}",
    "item": ".product",
    "title": "h2",
    "arranger": ".arranger",
    "order_number": ".order-number",
    "link": "h2 a"
  },
  "rate_limit_per_min": 6
}
```

| Key | Content |
|---|---|
| `format` | always `1` |
| `id` | the identifier: lower-case letters, digits and `-`, at most 64 characters |
| `version` | a positive whole number; raise it with every change |
| `name`, `country`, `website` | as in the form; `country` is optional |
| `adapter_type` | `structured_data`, `html_selectors` or the adapter of a plugin |
| `adapter_config` | the settings of the adapter: `search_url`, and for HTML selectors `item`, `title`, `composer`, `arranger`, `original`, `instrumentation`, `grade`, `duration`, `order_number`, `ismn`, `iswc`, `link` and `detail_…` for the product page; for structured data optionally `result_link` |
| `rate_limit_per_min` | 1 to 60, by default 6 |

Other keys are refused.

## Plugins

A publisher whose website needs custom logic can come as a **plugin**, a package that brings an adapter of its own. A plugin runs in the server with all its rights, so only the operator installs it, on the server, not in Anthology: see [Publisher plugins in the installation guide](https://github.com/anthology-music/anthology/blob/main/docs/install.md#publisher-plugins). If there are plugins, **Settings › Publishers** lists them with version, license and state, and says why one could not be loaded. A publisher whose plugin was removed shows as **Unavailable**.

## When a test search fails

| Message | What you can do |
|---|---|
| `robots.txt` disallows the address | The publisher does not want this page to be read; it cannot be used with this search. |
| The host has an internal address | For a catalogue in your own network, list its host in `ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS`, see [Configuration](./configuration). |
| The address does not belong to the website | The search URL and the product links must be on the same host as the website. |
| Nothing found | Try another title, or check the selectors. |

A server that reaches the internet only through a proxy cannot query publishers.
