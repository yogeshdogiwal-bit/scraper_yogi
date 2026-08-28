from typing import Any

from playwright.async_api import Page



FIELD_MAP = {
    "เลขสารบบ": "registry_number",
    "ประเภท": "type",
    "ชื่อผลิตภัณฑ์(TH)": "product_name_th",
    "ชื่อผลิตภัณฑ์(EN)": "product_name_en",
    "สถานะผลิตภัณฑ์": "product_status",
    "ชื่อผู้รับอนุญาต": "licensee_name",
    "ชื่อสถานที่": "place_name",
    "ที่ตั้ง": "location",
    "สถานะใบอนุญาตสถานที่": "venue_license_status",
}




async def wait_for_results_ready(
    page: Page
) -> None:

    loading_overlay = page.locator(
        ".loading-overlay"
    )

    try:

        await loading_overlay.wait_for(
            state="hidden",
            timeout=5000
        )

    except Exception:

        # The overlay may not exist on every
        # FDA page state.
        pass

    await page.wait_for_timeout(
        500
    )


# ============================================================
# CURRENT PAGE NUMBER
# ============================================================

async def get_current_page_number(
    page: Page
) -> str | None:

    selectors = [
        "button.p-paginator-page-selected",
        "[aria-current='page']",
        ".p-paginator-page.p-highlight",
    ]

    for selector in selectors:

        locator = page.locator(
            selector
        ).first

        try:

            if await locator.count() == 0:
                continue

            if not await locator.is_visible():
                continue

            value = (
                await locator.inner_text()
            ).strip()

            if value:

                return value

        except Exception:

            continue

    return None


# ============================================================
# NEXT PAGE
# ============================================================

async def go_to_next_page(
    page: Page
) -> bool:

    current_page = (
        await get_current_page_number(
            page
        )
    )

    if current_page is None:

        return False

    next_selectors = [
        "button.p-paginator-next",
        'button[aria-label*="next" i]',
        'button:has-text("ถัดไป")',
    ]

    next_button = None

    for selector in next_selectors:

        locator = page.locator(
            selector
        ).first

        try:

            if await locator.count() == 0:
                continue

            if not await locator.is_visible():
                continue

            next_button = locator

            break

        except Exception:

            continue

    if next_button is None:

        return False

    try:

        if await next_button.is_disabled():

            return False

    except Exception:

        pass

    # --------------------------------------------------------
    # Remember current first result.
    # This allows us to wait until the table changes.
    # --------------------------------------------------------

    rows = page.locator(
        "table tr"
    )

    old_first_row = ""

    try:

        if await rows.count() > 1:

            old_first_row = (
                await rows.nth(1)
                .inner_text()
            ).strip()

    except Exception:

        pass

    try:

        await next_button.click(
            timeout=5000
        )

    except Exception:

        return False

    await page.wait_for_timeout(
        500
    )

    await wait_for_results_ready(
        page
    )

    # --------------------------------------------------------
    # Wait for table contents to change.
    # --------------------------------------------------------

    if old_first_row:

        try:

            await page.wait_for_function(
                """
                (oldText) => {

                    const rows =
                        document.querySelectorAll(
                            "table tr"
                        );

                    if (rows.length < 2) {
                        return false;
                    }

                    return (
                        rows[1]
                        .innerText
                        .trim()
                        !== oldText.trim()
                    );
                }
                """,
                old_first_row,
                timeout=10000
            )

        except Exception:

            pass

    await wait_for_results_ready(
        page
    )

    await page.wait_for_timeout(
        500
    )

    return True



# SEARCH


async def search(
    page: Page,
    keyword: str
) -> None:

    # --------------------------------------------------------
    # Navigate to Thailand FDA search page.
    # --------------------------------------------------------

    search_url = (
        "https://porta.fda.moph.go.th/"
        "fda_search_center_new/"
        "?op=kwssl&lang=1&skin=s&db=Main&ww=Food%20products"
    )

    await page.goto(
        search_url,
        wait_until="domcontentloaded",
        timeout=60000
    )

    await page.wait_for_timeout(
        1500
    )

    # --------------------------------------------------------
    # Enter keyword.
    # --------------------------------------------------------

    search_input = page.locator(
        "#in_label"
    ).first

    await search_input.wait_for(
        state="visible",
        timeout=10000
    )

    await search_input.fill(
        keyword
    )

    # --------------------------------------------------------
    # Submit search.
    # --------------------------------------------------------

    search_button = page.get_by_role(
        "button",
        name="ค้นหา"
    ).first

    try:

        await search_button.wait_for(
            state="visible",
            timeout=5000
        )

        await search_button.click()

    except Exception:

        # Fallback to Enter if the button
        # cannot be clicked.
        await search_input.press(
            "Enter"
        )

    # --------------------------------------------------------
    # Wait for results.
    # --------------------------------------------------------

    await page.wait_for_timeout(
        500
    )

    await wait_for_results_ready(
        page
    )

    result_table = page.locator(
        "table"
    ).first

    await result_table.wait_for(
        state="visible",
        timeout=10000
    )

    await wait_for_results_ready(
        page
    )

    # Wait until at least one product row exists.
    rows = result_table.locator(
        "tr"
    )

    try:

        await rows.nth(1).wait_for(
            state="visible",
            timeout=10000
        )

    except Exception:

        # Search completed but there may be
        # no results.
        pass

    await page.wait_for_timeout(
        500
    )


# COLLECT RESULT LINKS


async def collect_result_links(
    page: Page,
    cfg: Any,
    config_path: str
) -> list[str]:

    result_urls: list[str] = []

    seen_urls: set[str] = set()

    # --------------------------------------------------------
    # Iterate ALL pagination pages.
    # --------------------------------------------------------

    while True:

        await wait_for_results_ready(
            page
        )

        current_page = (
            await get_current_page_number(
                page
            )
        )

        print(
            f"Collecting result URLs "
            f"from page "
            f"{current_page or '1'}"
        )

        # ----------------------------------------------------
        # Get current result table.
        # ----------------------------------------------------

        table = page.locator(
            "table"
        ).first

        rows = table.locator(
            "tr"
        )

        row_count = await rows.count()

        # ----------------------------------------------------
        # Process every product row.
        # ----------------------------------------------------

        for index in range(
            1,
            row_count
        ):

            try:

                # Re-query rows because the page can
                # re-render after popup interactions.
                table = page.locator(
                    "table"
                ).first

                rows = table.locator(
                    "tr"
                )

                if index >= await rows.count():

                    break

                row = rows.nth(
                    index
                )

                cells = row.locator(
                    "td"
                )

                if await cells.count() < 3:

                    continue

                # ------------------------------------------------
                # Product button.
                # ------------------------------------------------

                product_button = (
                    row.locator(
                        "button"
                    ).last
                )

                try:

                    await product_button.wait_for(
                        state="visible",
                        timeout=5000
                    )

                except Exception:

                    continue

                # ------------------------------------------------
                # Open product popup.
                # ------------------------------------------------

                try:

                    async with page.expect_popup(
                        timeout=10000
                    ) as popup_info:

                        await product_button.click(
                            timeout=5000
                        )

                    product_page = (
                        await popup_info.value
                    )

                except Exception:

                    continue

                try:

                    # ------------------------------------------------
                    # Wait for popup.
                    # ------------------------------------------------

                    await product_page.wait_for_load_state(
                        "domcontentloaded",
                        timeout=10000
                    )

                    await product_page.wait_for_timeout(
                        500
                    )

                    # ------------------------------------------------
                    # Capture popup URL.
                    # ------------------------------------------------

                    product_url = (
                        product_page.url
                    )

                    print(
                        f"    Popup URL: "
                        f"{product_url}"
                    )

                    # ------------------------------------------------
                    # Add unique URL.
                    # ------------------------------------------------

                    if (
                        product_url
                        and product_url
                        not in seen_urls
                    ):

                        seen_urls.add(
                            product_url
                        )

                        result_urls.append(
                            product_url
                        )

                finally:

                    # ------------------------------------------------
                    # Close popup immediately.
                    # No content extraction happens here.
                    # ------------------------------------------------

                    try:

                        await product_page.close()

                    except Exception:

                        pass

            except Exception:

                # Continue with the next result row.
                continue

        # --------------------------------------------------------
        # Move to next pagination page.
        # --------------------------------------------------------

        has_next_page = (
            await go_to_next_page(
                page
            )
        )

        if not has_next_page:

            break

    print(
        f"Collected total result URLs: "
        f"{len(result_urls)}"
    )

    return result_urls