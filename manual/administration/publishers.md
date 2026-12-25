# Publishers

Arrangements and medleys for wind bands often appear only in their publishers' catalogues. Register a publisher so that Anthology can read facts such as arranger, instrumentation, grade, duration and order number from its website. Only admins manage publishers, under **Settings › Publishers**.

Active publishers are searched for the works of your library: once a day for arrangements, medleys, adaptations and works with an arranger (at most 200 works per publisher and day, each again after 90 days), and for one work when an editor or admin starts **Search publishers** on [its page](../guide/works#searching-publishers).

## Your responsibility

You, as the operator, are responsible for following each publisher's terms of use. Read them before you activate a publisher, and only activate it if they allow automated metadata queries.

Anthology follows each website's `robots.txt` and your number of requests per minute, reads only web pages and JSON, stores pages for 30 days, and pauses when a website says it is overloaded. It identifies itself as Anthology.

## Adding a publisher

Choose **Add publisher** and enter the name, the country if you like, the website, the **Requests per minute** (6 is a considerate default) and the **Adapter**:

| Adapter | For | You configure |
|---|---|---|
| **Structured data** | websites that describe their products with schema.org data | the **Search URL** |
| **HTML selectors** | all other websites | the **Search URL** and CSS selectors for the results and their fields |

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

## When a test search fails

| Message | What you can do |
|---|---|
| `robots.txt` disallows the address | The publisher does not want this page to be read; it cannot be used with this search. |
| The host has an internal address | For a catalogue in your own network, list its host in `ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS`, see [Configuration](./configuration). |
| The address does not belong to the website | The search URL and the product links must be on the same host as the website. |
| Nothing found | Try another title, or check the selectors. |

A server that reaches the internet only through a proxy cannot query publishers.
