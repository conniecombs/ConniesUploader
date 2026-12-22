# Connie's Uploader User Tutorial

Version 4.0.0 uses PySide6 for the desktop interface. It reads your existing 3.x settings, templates, saved galleries, posting targets, history, and scheduled posts. Credentials stay in the operating system keyring. **Scheduled posting starts off every time you open the app.** Review any pending posts before enabling it.

See the [screenshots](../../README.md#screenshots) for a tour of the window.

## Start Here With a Small Upload

This test sends real files to Pixhost. Choose two small images you have permission to share publicly.

1. Under `Destination`, set `Image host` to `Pixhost.cc` and `Worker count` to `1`.
2. Turn off `One gallery per folder`, leave the gallery hash blank, and choose the correct `Content Type`.
3. Under `Queue and output`, choose `BBCode` as the template.
4. Use `File > Add files…` to select your images.
5. Select the batch and open `Batch options…`. Leave `ViperGirls thread` at `Do not post`.
6. Check the `Output` folder below the queue. Use `Choose…` to change it.
7. Click `Check upload` to find problems before sending files. Review `Upload checks` and use `Fix…` where available.
8. Click `Start upload`. When the upload finishes, check `Results` and click `Open` beside the output path.

The generated text file should contain clickable thumbnails like this one.

```bbcode
[url=https://...][img]https://...[/img][/url]
```

### Basic Terms

| Term | Meaning |
| --- | --- |
| Batch | Images uploaded together with a shared name, template, and optional posting target. |
| Host | The website that stores the uploaded images. |
| Template | The layout of the generated text, such as BBCode for forums. |
| Cover | An image featured separately when the template includes a cover placeholder. |
| Gallery | A host-side album, where supported. |
| Sidecar | The bundled Go program that handles upload requests. |
| Output | Generated text that you can copy, save, or post. |

## Main Window

Choose the destination and default settings on the left. Use the queue to review batches and edit them before uploading. Press `F6` to move between the queue, reports, and settings.

| Report | What to check |
| --- | --- |
| `Import checks` | Skipped files, empty folders, and other import problems. |
| `Upload checks` | Invalid files, credentials, gallery choices, posting targets, and output locations. |
| `Activity` | Recent events, including host responses and gallery progress. |
| `Results` | Upload totals and save results. |

Use `Copy` to copy selected report text or the whole report. If you hide the reports, reopen one from `View`.

## Basic Upload Workflow

Before starting, check each batch's order, covers, template, and posting target. Use `Check upload` for a separate check. `Start upload` also checks the queue before uploading. Choosing a forum target adds a confirmation step.

Watch each file's progress and status. `Uploaded` means the host returned a result. If a file fails, let the batch finish and inspect `Results` before retrying. Use `Copy output` to copy completed text or `Open` beside the output path to inspect the saved files.

### Example — Upload One Folder to Pixhost

1. Select `Pixhost.cc` and choose `Safe` or `Adult` under `Content Type` as appropriate.
2. Set `Thumbnail Size` to `250` and `Auto Covers` to `0`.
3. Set `Folders` to `One combined batch` and use `File > Add folder…` to choose `Example Set`.
4. Select the batch, open `Batch options…`, choose `BBCode` and `Do not post`, then save.
5. Click `Start upload`. A successful batch produces one formatted text file with clickable thumbnails. `Save Links.txt` adds a separate list of links.

### Example — Upload Several Folders as Separate Batches

Set `Folders` to `Immediate subfolders` **before** adding the parent of `Set 01`, `Set 02`, and `Set 03`. Check for three batches. Turn on `One gallery per folder` if each batch should have its own gallery on a supported host. Each successfully uploaded batch gets its own output file.

## Adding Files And Folders

Use `Add files…`, `Add folder…`, or drag files and folders into the queue. Loose files normally share a `Miscellaneous` batch. Enable `Separate batch for each loose file` before import to give each file its own batch.

| `Folders` option | How images are grouped |
| --- | --- |
| `One batch per folder` | Each folder containing images gets its own batch at every level. |
| `One combined batch` | Each selected folder and its descendants share one batch. |
| `Immediate subfolders` | Each direct child includes its deeper folders. Images in the parent form a separate batch. |

Supported extensions are `.jpg`, `.jpeg`, `.png`, `.gif`, `.bmp`, and `.webp`. The app accepts files up to 100 MiB and limits each scanned batch to 1,000 images. Hosts may impose smaller limits.

## Upload Queue

Select rows with `Ctrl+click` or `Shift+click`. Right-click a selection for available actions. Reorder and rename pending batches before uploading.

| Task | Action |
| --- | --- |
| Change the template or forum target | `Batch options…` (`Ctrl+B`) applies to the selected batches. Choose `Keep individual choices` when available to preserve mixed values. |
| Rename a batch | Select its heading or one of its images and press `F2`. |
| Move images or batches | Drag rows or use `Ctrl+Up`, `Ctrl+Down`, `Ctrl+Home`, or `Ctrl+End`. |
| Change image order | Right-click for `Sort batch by name`, `Sort batch by modified date`, or `Reverse batch order`. |
| Choose covers | Select images and click `Mark cover` or `Unmark`. Press `C` to toggle. |
| Remove queue entries | Use `Remove` or `Delete`. `Clear list` (`Ctrl+Delete`) clears the queue after confirmation. |
| Check or start | Use `Check upload` (`Ctrl+Shift+Return`) or `Start upload` (`Ctrl+Return`). |
| Stop | Click `Stop` or press `Esc` to cancel outstanding work. |
| Retry uploads | Use `Retry failed` (`Ctrl+R`) for failed or cancelled files, or right-click specific unsuccessful images to retry the selection. |
| Retry writing files | Use `Save output again` after fixing a save problem. This avoids uploading the images again. |

### Example — Reorder Images Before Upload

Expand the batch, select the images that belong together and drag them to the desired position. Move images into another pending batch by dropping them there. Review the order in `Batch options…` before uploading.

### Example — Use Multiple Cover Images

Select the images to feature, click `Mark cover`, and choose a template containing `#cover_images#`. This example places all covers above the rest of the batch.

```bbcode
[center][b]#batch_name#[/b]

#cover_images#

#all_images#[/center]
```

With four covers, all four appear above the regular images. With no covers the cover section is empty. Using `#cover_images#` keeps the same covers out of `#all_images#`. Use repeated `#cover_image#` only for a fixed number of slots.

## Main Settings

Click **Save preferences** to keep your choices for future launches. This includes the selected host, host options, folder grouping, output directory, default template, appearance, and window layout. Uploading alone does not save preferences.

| Setting | What it does |
| --- | --- |
| `Image host` | Changes the destination and available host settings. |
| `Worker count` | Sets the Go sidecar's overall worker pool from 1 to 16. Start with 1 for testing. |
| `Thread limit` | Caps concurrent files for the service from 1 to 10. With 8 workers and a limit of 4, the service receives at most 4 simultaneous uploads. |
| `Upload without signing in` | Skips saved account credentials for supported hosts. Imgur still needs a Client ID. |
| `One gallery per folder` | Requests a separate gallery per batch where supported. Turn it off to enter a manual gallery identifier. |
| `Template` | Supplies the default for batches without their own template selection. |
| `Show thumbnails on import` | Turn off before importing large batches to reduce memory use. |
| `Copy output on completion` | Copies generated text to the clipboard when a run completes. |
| `Close to tray` | Where available, closing the window leaves the app running. Use `File > Exit` or `Quit` in the tray to exit. |

## Service Settings

Choose a host under `Destination`. On hosts offering `Auto Covers`, choose 0–10 before import to mark the first images as covers. You can adjust them in the queue. `Save Links.txt` writes a separate file with one viewer link per line.

### Host Options

| Image host | Available settings |
| --- | --- |
| `Pixhost.cc` | `Content Type` (Safe or Adult), `Thumbnail Size` (150, 200, 250, 300, 350, 400, 450, 500), `Auto Covers`, `Save Links.txt`, and `Gallery Hash (Optional)`. |
| `IMX.to` | `Thumbnail Size` (100, 150, 180, 250, 300, 600), `Thumbnail Format` (Fixed Width, Fixed Height, Proportional, Square), `Auto Covers`, `Save Links.txt`, and `Gallery ID (Optional)`. |
| `TurboImageHost` | `Thumbnail Size` (150, 200, 250, 300, 350, 400, 500, 600), `Auto Covers`, `Save Links.txt`, and `Gallery ID (Optional)`. |
| `Vipr.im` | `Thumbnail Size` (100x100, 170x170, 250x250, 300x300, 350x350, 500x500, 800x800), `Auto Covers`, `Save Links.txt`, and `Gallery ID`. |
| `ImageBam` | `Content Type` (Safe or Adult), `Thumbnail Size` (100, 180, 250, 300), `Gallery Token (Optional)`, and `Save Links.txt`. |
| `Imgur` | `Thumbnail Size` (Small square, Large square, Small, Medium, Large, Huge), `Content Type` (Safe or NSFW), `Save Links.txt`, `Album ID (Optional)`, and `Image Title (Optional)`. |

If a 3.x Vipr gallery name has no matching ID, use `Galleries…` to pick the correct gallery or `Clear unmatched gallery` to discard the old selection.

## Credentials

Open `Tools > Host credentials…`, choose the relevant tab and click `Save` after making changes. Only edited fields are written to the system keyring. If a save fails, unlock the keyring and check which edits have already been saved.

| Workflow | Credentials needed |
| --- | --- |
| Pixhost uploads | None. |
| IMX uploads and gallery creation with a first image | IMX API key, username, and password. Website listing and deletion also need a signed-in session. |
| Vipr uploads and gallery refresh | Vipr username and password. |
| TurboImageHost account upload | Turbo username and password. |
| ImageBam account upload or automatic gallery creation | ImageBam email or username and password. |
| Imgur uploads | Client ID for anonymous uploads or an OAuth access token for account uploads. |
| ViperGirls posting | Enter the forum username and password separately in `Tools > ViperGirls tools… > Credentials…`. |

## Gallery Manager

Open `Tools > Gallery manager…` or click `Galleries…` in the main window. The manager starts with saved records. Select the host and use `Refresh from host` where available. Search by name, ID, or URL and sort by name, ID or hash, or last use. `Pin` keeps frequently used galleries at the top.

| Host | Gallery actions |
| --- | --- |
| IMX | Browse with `Next page` or `Sync all`. Enter a name and choose `Upload first image and create…`. The selected JPG, PNG, or GIF uploads immediately. |
| Vipr | Refresh the list or enter a name and click `Create gallery`. |
| ImageBam | Refresh galleries for a signed-in account and choose an existing one. |
| Pixhost | Enter a name and click `Create gallery`, or use `Import` with an existing URL or hash. `Reload saved` shows remembered galleries. Pixhost does not provide a live listing here. |

Use `Copy ID`, `Copy URL`, or `Open gallery` to check the destination. `Remove saved…` removes a Pixhost entry locally. **Delete on host…** affects the live IMX or Vipr gallery. Check the account and gallery before confirming.

### Example — Attach Uploads to an Existing Gallery

1. Disable `One gallery per folder` and open `Galleries…`.
2. Choose the host, refresh or import the gallery, select it, and click `Use as default`.
3. Check the selected host and identifier in `Destination` before uploading.

The template can use `#gallery_link#`, `#gallery_name#`, and `#gallery_id#`. When the host supplies no gallery name, the template uses the batch title.

### Example — Assign One Gallery to Specific Batches

Select the pending batches in the queue before opening the manager. Select a gallery on the matching host and click the assignment button, such as `Assign to 2 pending batches`. Other batches keep their existing settings. Select the same batches and use `Clear assignments` to remove their overrides.

### Example — One Gallery per Folder

Choose a supported host, save any required credentials, enable `One gallery per folder`, and import each folder as a separate batch. Check the batch names before starting.

- For IMX, names must be 1–100 characters using letters A–Z, digits, spaces, or `- _ . , ( ) [ ]`. Use `F2` to rename an invalid batch. The first image creates the gallery. If a request times out, check the account before retrying.
- Pixhost finalizes galleries after upload. If finalization fails, keep the generated image links and check the gallery page before uploading again.

## Template Editor

Open `Tools > Template editor…` or click `Edit…` beside `Template`. Choose the default template in the main window or override it per batch using `Batch options…`.

For standard thumbnails, start with `BBCode`. For forum posts, try `ViperGirls Gallery Post`. For a custom title and featured images, try this starter.

```bbcode
[center][b]#batch_name#[/b]

#cover_images#

#all_images#[/center]
```

### Template Editor Controls

| Control | Purpose |
| --- | --- |
| `Search names and text` and category filter | Find a saved template and select its name to load it. |
| `New…`, `Duplicate…`, `Rename…`, `Delete…` | Create or manage custom templates. Use `Reset…` to undo changes to one built-in template. |
| `Import…`, `Export all…` | Move saved templates between installations using JSON. |
| `Restore defaults…` | Resets all built-ins and removes custom templates and edits. Export your templates first. |
| `Insert` | Add placeholders, gallery conditions, and loops over images or covers. |
| `Format` | Apply bold, italic, underline, color, font, or size. |
| `Preview`, `Generated text`, `Copy generated text` | Inspect the rendered preview and the underlying text, or copy the sample. |
| `Save` | Validate the template and save your edits. |

### A Safe Template Editing Workflow

1. Select a test batch, open the editor, choose a built-in template, and click `Duplicate…`.
2. Change one part of the copy. Check `Preview` and `Generated text` as you work. Links are simulated. The editor uses up to 12 images from a batch, or three sample images when the queue is empty.
3. Click `Save`. Resolve validation errors, then select the saved template for your batch in `Batch options…`.

See the [Template Editor & Formats Tutorial](TEMPLATE_EDITOR_TUTORIAL.md) for loops, separators, conditional logic, format selection, and recipes.

### How Template Rendering Works

Templates combine literal text, placeholders, and optional blocks.

| Content type | Example | What happens |
| --- | --- | --- |
| Literal text | `[center]`, `Open Gallery`, blank lines | Kept as typed. |
| Placeholders | `#batch_name#`, `#gallery_link#`, `#all_images#` | Replaced with upload, gallery, batch, service, or posting data. |
| Template blocks | `[if gallery_link]...[/if]`, `[for image]...[/for]` | Resolved by Connie's Uploader before output is saved or posted. |

The final forum, Markdown, or HTML output should not contain raw app template tags such as `[if gallery_link]` or `[for image]`. Those tags are instructions for Connie's Uploader, not BBCode that ViperGirls or another forum understands.

An image placeholder can refer to a different image inside a loop.

| Location | `#image_url#`, `#thumb_url#`, `#direct_url#` mean |
| --- | --- |
| Outside a loop | The first image in the rendered batch. |
| Inside `[for image]` | The current regular image for that loop pass. |
| Inside `[for cover]` | The current selected cover image for that loop pass. |

Use `#all_images#`, `#all_full_images#`, and `#cover_images#` when the built-in formatting is good enough. Use loops when you need control over every image block.

### Built-In Templates

Use the category filter to narrow the template list.

| Category | Templates |
| --- | --- |
| `BBCode` | `BBCode`, `Basic List`, `Cover + Gallery ID` |
| `Markdown` | `Markdown`, `Reddit Markdown` |
| `HTML` | `HTML`, `HTML Page Wrapper` |
| `Forum` | `Vipr Forum (Center)`, `Vipr Forum (Simple)` |
| `ViperGirls` | `ViperGirls Gallery Post`, `ViperGirls Compact Grid`, `ViperGirls Full Image Post` |
| `Custom` | Templates you create, duplicate, rename, or import. |

Choose a ViperGirls template based on the layout you need.

- `ViperGirls Gallery Post` includes the batch title, optional gallery link, thread details, and clickable thumbnails.
- `ViperGirls Compact Grid` uses `[for image separator=space]` for a dense thumbnail grid.
- `ViperGirls Full Image Post` separates full-size images with blank lines and includes an optional gallery link.

Custom templates are saved in `~/.conniesuploader/templates.json`. Existing `user_templates.json` files are migrated into that location the first time the updated app runs.

Changes to individual templates are merged with saved changes from other windows. `Restore defaults…` replaces the entire collection. If the program finds unreadable template entries, check `File recovery details…` for backup information before making further edits.

`Import…` accepts a file made by `Export all…` or a plain JSON object mapping template names to text. Review the import summary for skipped or duplicate names.

### Template Placeholders

| Placeholder | Meaning |
| --- | --- |
| `#all_images#` | All uploaded images formatted as clickable thumbnails for the selected template format. |
| `#all_full_images#` | All uploaded images formatted as image embeds using `#direct_url#` (full size where known, otherwise the thumbnail image). |
| `#image_url#` | Viewer page URL for the first image when used directly, and for each image inside per-image formats. |
| `#thumb_url#` | Thumbnail URL for the first image when used directly, and for each image inside per-image formats. |
| `#direct_url#` | Image URL for the first image when used directly, and for each image inside per-image formats. It is the full-size image on IMX.to, Pixhost and Imgur, and the thumbnail image on hosts without a known full-size link (TurboImageHost, Vipr, ImageBam). It is never the viewer page. |
| `#gallery_link#` | Gallery URL built from the selected or created gallery. |
| `#gallery_name#` | Gallery name when known, otherwise the batch title. |
| `#gallery_id#` | Gallery ID or hash. |
| `#cover_images#` | All selected cover images rendered as clickable image blocks. The number of covers follows the batch's selected cover count. |
| `#cover_image#` | Clickable thumbnail block for the first selected cover image, or the first successful upload when no cover is selected. |
| `#cover_url#` | Raw thumbnail URL of the first selected cover image, or the first successful upload when no cover is selected. |
| `#cover_count#` | Number of selected cover images used by automatic cover placeholders and cover loops. |
| `#thumb_size#` | Thumbnail size used for the selected service. |
| `#image_count#` | Number of images in the generated batch output. |
| `#batch_name#` | Batch title. |
| `#folder_size#` | Total size of the readable files accepted into the current batch, formatted with up to two decimal places. |
| `#upload_date#` | Current preview/upload date. |
| `#service#` | Selected service label or preview service. |
| `#thread_name#` | Selected ViperGirls target name in preview/posting contexts. |
| `#thread_id#` | Selected ViperGirls thread ID in preview/posting contexts. |

The easiest cover placeholder is `#cover_images#`. It renders exactly the selected covers for the batch, so users do not need to edit the template when a post has one cover, four covers, or no covers.

Use `#cover_url#` for a raw thumbnail URL or `#cover_image#` for a clickable cover. Choose `Insert > #cover_image#` once for each fixed slot.

If a template contains `#cover_images#`, `[for cover]`, `#cover_image#`, or `#cover_url#`, the template engine uses selected cover thumbnails first and excludes those cover images from `#all_images#` so they are not duplicated.

The `Format` menu uses BBCode for ViperGirls and forum templates and HTML tags for HTML templates.

The editor detects HTML, BBCode, and Markdown from the template text. For plain text, a name containing `Markdown` or `HTML` sets that format. Other plain templates default to BBCode. The format affects image placeholders, formatting controls, and the preview. See [How Format Resolution Works](TEMPLATE_EDITOR_TUTORIAL.md#how-format-resolution-works) for the exact order.

### Template Conditionals

Use a conditional when a line, link, label, or whole section should appear only when certain upload data exists.

Wrap the optional content in an `[if]` block.

```text
[if placeholder_name]
content to show when the placeholder has a value
[/if]
```

For example, show an Open Gallery link only when the gallery has a URL.

```bbcode
[if gallery_link][url=#gallery_link#]Open Gallery[/url][/if]
```

The condition name is the placeholder name without `#`. `[if #gallery_link#]` also works, but `[if gallery_link]` is easier to read.

A value passes the check if it contains text after trimming spaces and is not numeric zero.

| Goal | Use |
| --- | --- |
| Show a gallery link only when one exists | `[if gallery_link]...[/if]` |
| Show gallery ID text only when an ID exists | `[if gallery_id]...[/if]` |
| Show ViperGirls target details only when a thread is selected | `[if thread_id]...[/if]` |
| Show optional thread name text | `[if thread_name]...[/if]` |

Use `[else]` to supply fallback content.

```bbcode
[b]Gallery:[/b] [if gallery_link][url=#gallery_link#]#gallery_name#[/url][else]No gallery link[/if]
```

An exact comparison checks for a specific value.

```text
[if gallery_id=PREV_123]This is the preview gallery.[/if]
[if thread_id=12345]Posting to the main thread.[/if]
[if gallery_name="Weekend Set"]Named gallery matched.[/if]
```

Comparison values are exact after surrounding quotes are removed. They are not wildcards, regular expressions, or partial matches.

To nest conditions, close the inner conditional before continuing the outer one.

```bbcode
[if gallery_link]
[url=#gallery_link#]Open Gallery[/url]
[if thread_id]
[size=1]Target: #thread_name# (thread #thread_id#)[/size]
[/if]
[else]
No gallery was created for #batch_name#.
[/if]
```

#### Conditional patterns

```bbcode
[if gallery_link]
[url=#gallery_link#][b]Open Full Gallery[/b][/url]

[/if]
```

```bbcode
[if thread_id]
[size=1]Posted to #thread_name# (#thread_id#)[/size]
[/if]
```

```bbcode
[if direct_url][img]#direct_url#[/img][else][url=#image_url#][img]#thumb_url#[/img][/url][/if]
```

The last pattern is most useful inside an image loop, where `#direct_url#`, `#image_url#`, and `#thumb_url#` refer to the current image.

#### Supported checks

| Need | Supported? | What to do |
| --- | --- | --- |
| Value exists | Yes | `[if gallery_link]...[/if]` |
| Value equals exact text | Yes | `[if gallery_id=abc123]...[/if]` |
| Fallback content | Yes | `[if gallery_link]Link[else]No link[/if]` |
| Nested checks | Yes | Put one `[if]...[/if]` inside another. |
| `and`, `or`, `not`, `contains`, `>`, `<` | No | Split the logic into simpler blocks or use exact comparisons. |

A count of `0` is false. The block `[if cover_count]Covers:[/if]` shows `Covers:` only when the template uses at least one cover. For an exact count, use `[if cover_count=1]` or `[if cover_count=0]`.

Truth checks on image placeholders see the same values the output uses. `[if all_images]`, `[if cover_images]`, and `[if cover_count]` reflect the images and covers the template actually outputs, and `[if cover_image]` or `[if cover_url]` is true whenever the batch has an image, because those placeholders fall back to the first image when no cover is selected. An image that a branch sets aside as a cover is always output by that same branch.

### Template Image And Cover Loops

Use a loop when you want to design the repeated output for each image yourself.

Use this shortcut for the whole group of regular images.

```bbcode
#all_images#
```

To customize each image, expand the shortcut into a loop.

```bbcode
[for image separator=space][url=#image_url#][img]#thumb_url#[/img][/url][/for]
```

An image loop runs once for each regular image in the batch.

| Placeholder | Meaning inside `[for image]` |
| --- | --- |
| `#image_url#` | Viewer/page URL for the current image. |
| `#thumb_url#` | Thumbnail URL for the current image. |
| `#direct_url#` | Full-size image URL where available, otherwise the thumbnail URL. |
| `#batch_name#`, `#service#`, `#gallery_link#`, `#thread_id#` | Still refer to the overall batch/posting context. |

Do not put `#all_images#` inside `[for image]`. That repeats the entire image list once for every image. Use the per-image placeholders instead.

A cover loop runs once per selected cover.

```bbcode
[for cover separator=blankline]
[url=#image_url#][img]#thumb_url#[/img][/url]
[/for]
```

Inside `[for cover]`, the image placeholders refer to the current cover. If no covers are selected, the loop outputs nothing.

When a template uses `#cover_images#`, `[for cover]`, `#cover_image#`, or `#cover_url#`, selected covers are treated as covers first and are excluded from regular `#all_images#` and `[for image]` output. This prevents the same upload from appearing once as a cover and again in the main grid.

#### Supported separators

| Separator | Output between loop blocks |
| --- | --- |
| No separator option | One line break, the same as `separator=newline`. |
| `separator=space` | One space. |
| `separator=newline` or `separator=line` | One line break. |
| `separator=blankline` or `separator=blank` | A blank line. |
| `separator=comma` | Comma plus space. |
| `separator=none` or `separator=empty` | No separator. |
| `separator=", "` | A custom quoted separator. |
| `sep=" \| "` | Same as `separator`, shorter to type. |
| `separator="\n---\n"` | Custom separator using escaped line breaks. |
| `separator="[hr]"` | A quoted separator may contain `]`. |

The separator goes between complete loop blocks. One line break after the opening tag and one before `[/for]` let you lay out the loop across three lines without adding breaks to the output. Further blank lines repeat with each image.

#### Common loop patterns

```bbcode
[center][for image separator=space][url=#image_url#][img]#thumb_url#[/img][/url][/for][/center]
```

```bbcode
[for image separator=blankline]
[if direct_url][img]#direct_url#[/img][else][url=#image_url#][img]#thumb_url#[/img][/url][/if]
[/for]
```

```bbcode
[center][b]#batch_name#[/b]

[for cover separator=blankline]
[url=#image_url#][img]#thumb_url#[/img][/url]
[/for]

[for image separator=space][url=#image_url#][img]#thumb_url#[/img][/url][/for][/center]
```

```markdown
[for image separator=newline]
[![Image](#thumb_url#)](#image_url#)
[/for]
```

Place a condition inside a loop to supply a fallback when a URL is missing.

```bbcode
[for image separator=blankline]
[if direct_url][img]#direct_url#[/img][else][url=#image_url#][img]#thumb_url#[/img][/url][/if]
[/for]
```

Place a loop inside a conditional to show it only when the condition is met.

```bbcode
[if gallery_link]
[url=#gallery_link#]Open Gallery[/url]

[/if][for image separator=space][url=#image_url#][img]#thumb_url#[/img][/url][/for]
```

### Copy-Paste Template Examples

These examples can be pasted into the Template Editor and saved as new templates.

#### Simple Forum Thumbnails

Use this for a normal forum post with all images as clickable thumbnails.

```bbcode
[center]
#all_images#
[/center]
```

The resulting text might look like this.

```bbcode
[center]
[url=https://host/view1][img]https://host/thumb1.jpg[/img][/url] [url=https://host/view2][img]https://host/thumb2.jpg[/img][/url]
[/center]
```

#### Title, Covers, Then Thumbnails

Use this when you mark one or more cover images in the queue.

```bbcode
[center][b]#batch_name#[/b]

#cover_images#

#all_images#[/center]
```

The placeholders reflect your batch and cover selections.

- `#batch_name#` becomes the batch/folder name.
- `#cover_images#` becomes however many covers you selected.
- `#all_images#` becomes the remaining non-cover images.

#### Gallery Link Only When A Gallery Exists

Use this when some uploads have galleries and others do not.

```bbcode
[center][b]#batch_name#[/b]

[if gallery_link][url=#gallery_link#]Open Gallery[/url]

[/if]#cover_images#

#all_images#[/center]
```

If `#gallery_link#` is empty, the `Open Gallery` line disappears.

#### Compact Grid

Use this when you want thumbnails on one dense line.

```bbcode
[center][for image separator=space][url=#image_url#][img]#thumb_url#[/img][/url][/for][/center]
```

#### Full Images With Blank Lines

Use this when the host provides useful direct image links and you want full embeds.

```bbcode
[center][b]#batch_name#[/b]

[for image separator=blankline][img]#direct_url#[/img][/for][/center]
```

#### Markdown Links

Use this outside forums when Markdown is wanted.

```markdown
# #batch_name#

#all_images#
```

Use a Markdown built-in template for Markdown output so image formatting is generated correctly.

#### HTML Page

Use this when you specifically want HTML output, not forum BBCode.

```html
<html>
<body>
<h2>#batch_name#</h2>
#all_images#
</body>
</html>
```

Choose an HTML template to insert HTML tags with the `Format` menu.

### Template Mistakes And Fixes

| Mistake | What happens | Fix |
| --- | --- | --- |
| Using `<img>` or `<span>` in a ViperGirls/forum template | The forum may show broken text or reject formatting. | Use `[img]`, `[url]`, `[b]`, `[color]`, and `[size]` instead. |
| Typing `#cover_url#` when you want a clickable image | Only the raw thumbnail URL appears. | Use `#cover_image#` for one fixed cover or `#cover_images#` for all selected covers. |
| Forgetting `[/if]` | Save/preview validation fails. | Add the missing closing tag. |
| Forgetting `[/for]` | Save/preview validation fails. | Add the missing closing tag. |
| Adding `[else]` inside a loop without an `[if]` | Save/preview validation fails. | Put `[else]` only inside `[if]...[/if]`. |
| Adding two `[else]` branches to one conditional | Save/preview validation fails. | Split the logic into separate conditionals. |
| Using an unknown placeholder like `#folder#` | Save/preview validation fails. | Use `#batch_name#` for the folder/batch title. |
| Putting `#all_images#` inside `[for image]` | The whole image list repeats once per image. | Use `#image_url#`, `#thumb_url#`, or `#direct_url#` inside loops. |
| Expecting `[if cover_count]` to match zero | A numeric zero is false. | Use `[if cover_count=0]` to match zero explicitly. |
| Using `[for image]` and wondering why covers are missing | Cover-aware templates reserve selected covers for cover output. | Use `[for cover]...[/for]` for covers and `[for image]...[/for]` for the remaining images. |
| Expecting `[if]` to work on ViperGirls directly | ViperGirls does not understand app template tags. | Let Connie's Uploader render the template before posting. Raw `[if]` tags should not appear in final output. |

## Output Files

The `Output` field shows the destination for generated files. Use `Choose…` to change it. Successful batches produce a formatted file named after the batch and timestamp, such as `Sample_Gallery_20260522_0859.txt`. The app keeps a history copy under `~/.conniesuploader/history/`.

### Example Output Folder

With `Save Links.txt` enabled, a completed batch called `Sample Gallery` may produce these files.

```text
Output/
  Sample_Gallery_20260621_1430.txt
  Sample_Gallery_20260621_1430_links.txt
```

The first file contains the formatted text. The second holds one raw viewer link per line. A batch with failed or cancelled images produces a `_FAILED.txt` report. Use `Retry failed` to complete it.

### If You Cannot Find the Output

Check `Results` and click `Open` beside the output path. If writing failed, fix the folder permissions or choose a writable folder, then click `Save output again`. Use `Copy output` to keep the available text before clearing the queue.

## ViperGirls Posting

Keep `ViperGirls thread` set to `Do not post` when you only want to upload images or plan to schedule the output later.

1. Open `Tools > ViperGirls tools…`. Click `Credentials…`, save the forum username and password, then use `Test login`.
2. Under `Add posting target`, enter the thread URL or ID. Add a fallback name, tags, or notes if needed and click `Save target`.
3. Select the target, click `Validate`, and verify the destination with `Open thread`. Use `Refresh names` to update saved titles. `Import…`, `Export selected…`, and `Export all…` move saved targets via JSON.

### Safe ViperGirls Dry Run

Add two test images and select the batch. In `Batch options…`, choose a saved thread and `ViperGirls Gallery Post`. Check the thread ID and sample BBCode. Use `Copy preview` to inspect the text, then **Cancel** to leave the original choices unchanged. This preview uses simulated links and sends no images or posts.

A preview might look like this.

```bbcode
[center][b]Batch Name[/b]
[url=https://...]Open Gallery[/url]
[size=1]Target: Thread Name (thread 12345)[/size]

[url=https://image-host/view][img]https://image-host/thumb.jpg[/img][/url]
[/center]
```

If the preview contains raw `<span>`, `<img>`, or `<a href=...>` tags, switch to a BBCode/ViperGirls template before posting.

### ViperGirls With Covers Example

Select the images to feature and click `Mark cover`. In `Tools > Template editor…`, save a copy of a template with this layout.

```bbcode
[center][b]#batch_name#[/b]

[if gallery_link][url=#gallery_link#]Open Gallery[/url]

[/if]#cover_images#

#all_images#[/center]
```

Select the saved template in `Batch options…`. Check the sample to confirm the covers appear once at the top.

### Publish After Upload

Select the batches, choose the intended template and thread in `Batch options…`, then click `Save`. Click `Check upload` to review problems. When you click `Start upload`, the app asks you to confirm each posting plan. Review the sample links and thread IDs, then choose `Upload and post` only if you want to publish.

The app queues completed, successfully saved batches in order. Check `Tools > Posting history…` for results. Use `Open thread`, `Copy post`, or `Copy error` to inspect failures. Check the live thread before retrying to avoid duplicate replies.

### Schedule Output for Later

**Scheduled posting is off at every launch. Starting it can immediately publish all overdue posts, including posts saved in 3.x.** Close other copies of the app and review `Tools > Scheduled posts…` before enabling it. Select any unwanted pending post and use `Cancel post…`.

1. Upload with `Do not post` to avoid sending a reply immediately.
2. Click `Schedule output…`. This combines the available output from the latest run into one post. Review the full text, `Target thread`, and `Local time`.
3. Click `Schedule` to save the post. If asked to start the scheduler, choose `No` to leave posts pending or `Yes` to run it for this session.
4. Use `Tools > Run scheduled posts` to start or stop processing. Turning it off keeps pending posts saved. Keep the uploader running while you want posts sent. Closing to the tray keeps the app running.
5. Review `Scheduled posts…` after the due time. For an unconfirmed post, check the thread before rescheduling. The app will not automatically retry it.

## Menus

### File

`Add files…`, `Add folder…`, `Check upload`, and `Save output again` match the main window actions. `Exit` quits the application even if `Close to tray` is enabled.

### Tools

| Menu item | Purpose |
| --- | --- |
| `Host credentials…` | Save image host credentials in the operating system keyring. |
| `Batch options…` | Set a template and optional forum target, then preview the selected batches. |
| `Template editor…` | Create, test, and manage output formats. |
| `Gallery manager…` | Select a default gallery or assign one to specific pending batches. |
| `ViperGirls tools…` | Manage forum credentials and saved thread targets. |
| `Posting history…` | Inspect posting attempts. |
| `Schedule output…` | Save the latest generated output as a future post. |
| `Scheduled posts…` | Review saved posts and cancel pending ones. |
| `Run scheduled posts` | Enable or stop the scheduler for this session. |
| `Windows Explorer shortcut…` | Manage the folder context menu entry on Windows. |
| `Diagnostics…` | Inspect application, queue, and file recovery information. |

### View

Open `Activity`, `Import checks`, `Upload checks`, or `Results`. `Clear activity` clears the session log. `Show thumbnails on import` and `Separate batch for each loose file` mirror the sidebar settings. Use `Appearance` to choose `System`, `Light`, or `Dark`, and `Reset layout` to restore the window layout.

## Configuration And Data Locations

| Data | Location |
| --- | --- |
| App settings | `~/.conniesuploader/user_settings.json` |
| Custom templates | `~/.conniesuploader/templates.json` |
| Gallery cache, pinned galleries, and last-used gallery timestamps | `~/.conniesuploader/gallery_cache.json` |
| Output for current sessions | Folder shown in `Output`, initially `Output/` |
| Persistent output history | `~/.conniesuploader/history/` |
| Saved ViperGirls posting targets | `~/.conniesuploader/saved_threads.json` |
| ViperGirls posting history | `~/.conniesuploader/posting_history.json` |
| ViperGirls scheduled posts | `~/.conniesuploader/scheduled_posts.json` |
| Session activity | In memory only for the current app session |
| Credentials | Operating system keyring |
| Crash/debug log | `crash_log.log` |

## How The Program Works

The Python desktop application uses PySide6 for the interface. It validates the queue and host settings, then sends upload instructions to the bundled Go sidecar. The sidecar runs requests and reports progress. Python renders the returned links into the chosen template, saves the text, and handles any confirmed forum posts.

For implementation details, see [Architecture](../ARCHITECTURE.md).

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| Upload fails immediately | Inspect `Activity` and `Upload checks`. Right-click the failed file to copy the error. Check `Tools > Diagnostics…` for more information. |
| A host rejects credentials | Unlock the keyring, review `Host credentials…`, and check whether `Upload without signing in` is enabled. |
| Gallery list is empty | Clear the search and refresh the selected host. Pixhost lists only saved or imported galleries. Verify remembered IDs before reuse. |
| IMX requires browser verification | Check the gallery on the website. `IMX session…` accepts a session cookie, but browser verification may still be required. |
| A host rate-limits requests or times out | Lower `Worker count` and `Thread limit` to 1 or 2 and try a smaller batch. |
| Large imports are slow | Turn off `Show thumbnails on import` before adding files. Split large selections into smaller folders. |
| Images are in the wrong order | Reorder pending images in the queue and check the template's cover placeholders. |
| Covers are missing or repeat | Mark the intended covers and use the [multiple cover example](#example--use-multiple-cover-images). |
| A ViperGirls post is missing | Check the batch target, posting history and destination thread. For scheduled posts, check that the scheduler is running. |
| The uploader sidecar is missing | Reinstall the full package. For source builds, build `uploader.exe` on Windows or `uploader` on Linux and macOS. |

### ViperGirls Shows HTML Instead of BBCode

Use BBCode in a forum template.

```bbcode
[url=https://example.com][img]https://example.com/thumb.jpg[/img][/url]
```

Replace HTML links such as the following before posting.

```html
<a href="https://example.com"><img src="https://example.com/thumb.jpg"></a>
```

## Responsible Use

Only upload content you have the right to share, and follow each host's terms of service. Content-type settings such as `Safe`, `Adult`, or `NSFW` should match the uploaded material.
