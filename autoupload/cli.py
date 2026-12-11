"""Command line entry point: ``python -m autoupload <command>``."""

from __future__ import annotations

import argparse
from dataclasses import replace
import os
import random
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import requests

from . import crosspost, schedule
from .config import ConfigError, load_config
from .instagram import (
    DEFAULT_API_BASE,
    DEFAULT_API_VERSION,
    InstagramClient,
    InstagramError,
    MediaRejected,
    Post,
)
from .notify import notify
from .queue import (
    Item,
    account_hashtags,
    archive,
    compose_caption,
    follow_ups,
    in_posting_order,
    is_video,
    load_queue,
    posted_count,
    variant,
    variant_caption,
)

_sleep = time.sleep
CLAIM_WINDOW_MINUTES = 30


def load_dotenv(path: Path) -> None:
    """Minimal .env loader for local runs; real environment variables win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def settings(root: Path, env: dict) -> dict:
    config = load_config(root)
    if env.get("DEFAULT_CAPTION"):
        config["caption"]["default"] = env["DEFAULT_CAPTION"]
    return config


def public_base_url(env: dict) -> str:
    """Where the repository's files are reachable over public HTTPS."""
    explicit = (env.get("PUBLIC_BASE_URL") or "").strip()
    if explicit:
        return explicit.rstrip("/")
    repo = env.get("GITHUB_REPOSITORY")
    ref = env.get("AUTOUPLOAD_REF") or env.get("GITHUB_SHA")
    if repo and ref:
        return f"https://raw.githubusercontent.com/{repo}/{ref}"
    raise ConfigError(
        "Set PUBLIC_BASE_URL to the public HTTPS address that serves this "
        "repository's files (Instagram downloads media from a URL)."
    )


def media_url(base: str, root: Path, path: Path) -> str:
    rel = path.resolve().relative_to(root.resolve()).as_posix()
    return f"{base}/{quote(rel)}"


def check_reachable(url: str, session) -> None:
    try:
        resp = session.get(url, stream=True, timeout=30)
        status = resp.status_code
        resp.close()
    except requests.RequestException as exc:
        raise ConfigError(f"Media URL is not reachable: {url} ({exc})") from exc
    if status != 200:
        raise ConfigError(
            f"Media URL returned HTTP {status}: {url}\n"
            "Instagram must be able to download the file without logging in. "
            "If this repository is private, set PUBLIC_BASE_URL to a public host."
        )


def make_client(env: dict, session) -> InstagramClient:
    missing = [k for k in ("IG_USER_ID", "IG_ACCESS_TOKEN") if not env.get(k)]
    if missing:
        raise ConfigError(f"Missing required setting(s): {', '.join(missing)}")
    return InstagramClient(
        env["IG_USER_ID"],
        env["IG_ACCESS_TOKEN"],
        api_base=env.get("IG_API_BASE") or DEFAULT_API_BASE,
        api_version=env.get("IG_API_VERSION") or DEFAULT_API_VERSION,
        session=session,
    )


def make_clients(config: dict, env: dict, session) -> dict[str, InstagramClient]:
    """One client per Instagram account, in the order they are configured."""
    accounts = config.get("accounts") or {}
    if not accounts:
        return {"main": make_client(env, session)}
    clients = {}
    for name, spec in accounts.items():
        if not isinstance(spec, dict):
            raise ConfigError(f"autoupload.toml: [accounts.{name}] must be a table")
        id_secret = spec.get("user_id_secret", "IG_USER_ID")
        token_secret = spec.get("token_secret", "IG_ACCESS_TOKEN")
        user_id = str(spec.get("user_id") or env.get(id_secret) or "")
        token = env.get(token_secret) or ""
        if not user_id:
            raise ConfigError(f"Account '{name}': no user_id set and secret {id_secret} is empty")
        if not token:
            raise ConfigError(f"Account '{name}': secret {token_secret} is empty")
        clients[name] = InstagramClient(
            user_id,
            token,
            api_base=env.get("IG_API_BASE") or DEFAULT_API_BASE,
            api_version=env.get("IG_API_VERSION") or DEFAULT_API_VERSION,
            session=session,
        )
    return clients


def describe(item: Item) -> str:
    kind = f"carousel of {len(item.media)}" if item.kind == "carousel" else item.kind
    caption = item.caption.replace("\n", " ")
    if len(caption) > 60:
        caption = caption[:57] + "..."
    tail = f"caption: {caption!r}" if caption else "(no caption)"
    return f"{item.name} [{kind}] {tail}"


def _token_details(env: dict, session) -> None:
    """Print when a Facebook Login token expires and whether it may publish."""
    from .instagram import GraphAPI

    base = (env.get("IG_API_BASE") or DEFAULT_API_BASE).rstrip("/")
    if "graph.instagram.com" in base:
        return  # Instagram Login tokens have no inspection endpoint
    token = env["IG_ACCESS_TOKEN"]
    version = env.get("IG_API_VERSION") or DEFAULT_API_VERSION
    try:
        data = GraphAPI(f"{base}/{version}", token, session=session).call(
            "GET", "debug_token", input_token=token
        ).get("data", {})
    except InstagramError as exc:
        print(f"(could not read token details: {exc})")
        return
    expires = data.get("expires_at")
    if expires:
        left = datetime.fromtimestamp(expires, timezone.utc) - datetime.now(timezone.utc)
        hours = left.total_seconds() / 3600
        when = f"{hours / 24:.0f} days" if hours >= 48 else f"{hours:.1f} hours"
        print(f"Token expires in {when}.")
        if hours < 48:
            print("  WARNING: this is a short-lived token. Extend it in Meta's Access Token Debugger.")
    else:
        print("Token does not expire.")
    scopes = set(data.get("scopes") or [])
    for scope, purpose in (
        ("instagram_content_publish", "posting"),
        ("instagram_manage_comments", "first comments"),
        ("instagram_manage_insights", "insights report"),
        ("pages_show_list", "find Facebook Pages"),
        ("pages_manage_posts", "post to Facebook Pages"),
        ("pages_read_engagement", "read Facebook Pages"),
        ("business_management", "Pages owned by a Business portfolio"),
    ):
        print(f"  {'yes' if scope in scopes else 'NO '}  {scope} ({purpose})")


def _diagnose(env: dict, session) -> None:
    """Work out which ID and API host this token actually belongs to."""
    from .instagram import GraphAPI

    token = env["IG_ACCESS_TOKEN"]
    version = env.get("IG_API_VERSION") or DEFAULT_API_VERSION
    print("\nLooking for the right settings for this token...")

    try:
        me = GraphAPI(f"https://graph.instagram.com/{version}", token, session=session).call(
            "GET", "me", fields="user_id,username"
        )
        print(
            "This is an Instagram Login token. Set:\n"
            "  variable IG_API_BASE = https://graph.instagram.com\n"
            f"  secret   IG_USER_ID  = {me.get('user_id') or me.get('id')}"
            f"   (@{me.get('username', '?')})"
        )
        return
    except InstagramError:
        pass

    facebook = GraphAPI(f"{DEFAULT_API_BASE}/{version}", token, session=session)
    try:
        pages = facebook.call(
            "GET", "me/accounts", fields="name,instagram_business_account{id,username}"
        ).get("data", [])
    except InstagramError as exc:
        print(f"The token was not accepted by Facebook or Instagram: {exc}")
        return
    linked = [p for p in pages if p.get("instagram_business_account")]
    if linked:
        print("This is a Facebook Login token. Leave IG_API_BASE unset and set:")
        for page in linked:
            account = page["instagram_business_account"]
            print(
                f"  secret IG_USER_ID = {account['id']}   (@{account.get('username', '?')}, "
                f"linked to the Facebook Page '{page.get('name', '?')}')"
            )
    elif pages:
        names = ", ".join(f"'{p.get('name', '?')}'" for p in pages)
        print(
            f"This is a Facebook Login token and it can see the Page(s) {names}, but none "
            "has an Instagram professional account linked. Link the Instagram account to "
            "the Page (Page settings > Linked accounts > Instagram), or generate the token "
            "through Instagram Login instead."
        )
    else:
        print(
            "This is a Facebook Login token but it cannot see any Facebook Page. Regenerate "
            "it with the permissions pages_show_list, pages_read_engagement, instagram_basic "
            "and instagram_content_publish, selecting your Page when asked; or generate the "
            "token through Instagram Login instead."
        )


# -- commands ---------------------------------------------------------------


def cmd_list(args, env, session) -> int:
    config = settings(args.root, env)
    items = load_queue(args.root / "queue", config)
    if not items:
        print("Queue is empty.")
        return 0
    bad = 0
    for number, item in enumerate(items, 1):
        held = f" (held until {item.not_before:%Y-%m-%d %H:%M})" if item.not_before else ""
        print(f"{number:>3}. {describe(item)}{held}")
        for problem in item.problems:
            print(f"       ! {problem}")
        for fix in item.fixes:
            print(f"       ~ {fix}")
        bad += bool(item.problems)
    print(f"\n{len(items)} queued, {bad} with problems. '~' lines are fixed by `prepare`.")
    return 1 if bad else 0


def cmd_check(args, env, session) -> int:
    config = settings(args.root, env)
    clients = make_clients(config, env, session)
    failed = 0
    for name, client in clients.items():
        label = "" if name == "main" else f" [{name}]"
        try:
            info = client.account()
        except InstagramError as exc:
            print(f"Instagram credentials{label} do NOT work: {exc}")
            failed += 1
            continue
        print(f"Instagram credentials{label} OK: @{info.get('username', '?')}")
    if failed:
        _diagnose(env, session)
        return 2
    _token_details(env, session)
    _reachable_accounts(env, session)
    active = crosspost.targets(config, env, session)
    for name, wanted in config["crosspost"].items():
        if wanted:
            if name not in active and any(k.startswith(f"{name}:") for k in active):
                continue  # only per-account Pages: reported below
            state = "credentials present" if name in active else "enabled but credentials missing"
            print(f"Cross-post to {name}: {state}")
    _reachable_pages(env, session)
    for key, page in active.items():
        if key.startswith("facebook:"):
            try:
                page._page_token()
                info = page.call("GET", page.page_id, fields="name")
                print(f"Facebook Page for {key[9:]} OK: {info.get('name', '?')}")
            except InstagramError as exc:
                print(f"Facebook Page for {key[9:]} does NOT work: {exc}")
    return 0


def _reachable_accounts(env: dict, session) -> None:
    """List every Instagram account this Facebook Login token can post to."""
    from .instagram import GraphAPI

    base = (env.get("IG_API_BASE") or DEFAULT_API_BASE).rstrip("/")
    if "graph.instagram.com" in base:
        return
    version = env.get("IG_API_VERSION") or DEFAULT_API_VERSION
    token = env["IG_ACCESS_TOKEN"]
    graph = GraphAPI(f"{base}/{version}", token, session=session)
    ids: list[str] = []
    try:
        # The token records exactly which accounts the owner ticked.
        data = graph.call("GET", "debug_token", input_token=token).get("data", {})
        for grant in data.get("granular_scopes") or []:
            if grant.get("scope") in ("instagram_content_publish", "instagram_basic"):
                ids += [i for i in grant.get("target_ids") or [] if i not in ids]
    except InstagramError:
        pass
    if not ids:
        try:
            pages = graph.call(
                "GET", "me/accounts", fields="instagram_business_account{id}", limit="100"
            ).get("data", [])
            ids = [p["instagram_business_account"]["id"] for p in pages
                   if p.get("instagram_business_account")]
        except InstagramError:
            pass
    if not ids:
        print("(could not list the accounts this token covers)")
        return
    print("Instagram accounts this token can post to:")
    for account_id in ids:
        try:
            name = "@" + graph.call("GET", account_id, fields="username").get("username", "?")
        except InstagramError:
            name = "(name unavailable)"
        # Spaced out so the log's secret masking cannot hide the number.
        print(f"  {name}  user_id: {' '.join(str(account_id))}")


def _reachable_pages(env: dict, session) -> None:
    """List the Facebook Pages this token may post to, with their ids."""
    from .instagram import GraphAPI

    base = (env.get("IG_API_BASE") or DEFAULT_API_BASE).rstrip("/")
    if "graph.instagram.com" in base:
        return
    graph = GraphAPI(f"{base}/{env.get('IG_API_VERSION') or DEFAULT_API_VERSION}",
                     env["IG_ACCESS_TOKEN"], session=session)
    try:
        pages = graph.call("GET", "me/accounts", fields="id,name,tasks,instagram_business_account{username}",
                           limit="100").get("data", [])
    except InstagramError as exc:
        print(f"(could not list Facebook Pages: {exc})")
        return
    if not pages:
        # Pages owned through a Business portfolio may not appear in me/accounts,
        # but the token still records which Pages were ticked.
        try:
            data = graph.call("GET", "debug_token", input_token=env["IG_ACCESS_TOKEN"]).get("data", {})
            ids = []
            for grant in data.get("granular_scopes") or []:
                print(f"  grant {grant.get('scope')}: "
                      f"{len(grant.get('target_ids') or [])} target(s)" if grant.get("target_ids") is not None
                      else f"  grant {grant.get('scope')}: all")
                if grant.get("scope", "").startswith("pages_"):
                    ids += [i for i in grant.get("target_ids") or [] if i not in ids]
            for page_id in ids:
                try:
                    info = graph.call("GET", page_id, fields="id,name,access_token")
                    can = "can post" if info.get("access_token") else "no Page token"
                except InstagramError as exc:
                    info, can = {"id": page_id, "name": "?"}, f"error: {exc}"
                pages.append(info)
                print(f"Facebook Page {info.get('name')} ({can}): facebook_page_id {' '.join(str(page_id))}")
        except InstagramError as exc:
            print(f"(could not read the token's Page grants: {exc})")
        if pages:
            return
        print("Facebook Pages: none (the token lacks pages_show_list, or no Page was ticked)")
    for p in pages:
        ig = (p.get("instagram_business_account") or {}).get("username")
        can = "can post" if "CREATE_CONTENT" in (p.get("tasks") or []) else "cannot post"
        # Spaced out so the log's secret masking cannot hide the number.
        print(f"Facebook Page {p.get('name')} ({can}; Instagram @{ig or '-'}): "
              f"facebook_page_id {' '.join(str(p['id']))}")


def cmd_lookup(args, env, session) -> int:
    """Find another professional account's user id from its handle."""
    client = make_client(env, session)
    handle = args.handle.lstrip("@")
    info = client.call(
        "GET", client.user_id, fields=f"business_discovery.username({handle}){{id,username}}"
    ).get("business_discovery", {})
    # Spaced out so the log's secret masking cannot hide the number.
    print(f"@{info.get('username', handle)}  user_id: {' '.join(str(info.get('id', '?')))}")
    try:
        other = InstagramClient(
            str(info["id"]), env["IG_ACCESS_TOKEN"],
            api_base=env.get("IG_API_BASE") or DEFAULT_API_BASE,
            api_version=env.get("IG_API_VERSION") or DEFAULT_API_VERSION, session=session,
        )
        other.account()
        print("The current token CAN manage this account.")
    except (InstagramError, KeyError) as exc:
        print(f"The current token can NOT manage this account yet: {exc}")
    return 0


def cmd_prepare(args, env, session) -> int:
    from . import prepare, preview

    root = args.root
    config = settings(root, env)
    queue_dir = root / "queue"
    print("Checking images...")
    fixed = prepare.prepare_images(queue_dir, config)
    stories = prepare.prepare_story_cards(root, config)
    if stories:
        print(f"{stories} Story picture(s) made.")
    drafted = 0
    if config["ai"]["enabled"] and not args.no_ai:
        if env.get("ANTHROPIC_API_KEY"):
            print("Drafting missing captions...")
            drafted = prepare.prepare_captions(queue_dir, config)
        else:
            print("AI captions are enabled but ANTHROPIC_API_KEY is not set; skipping.")
    preview.write_preview(root, config, datetime.now(timezone.utc))
    print(f"{fixed} image(s) fixed, {drafted} caption(s) drafted, QUEUE.md updated.")
    return 0


def brand_for(config: dict, account: str = "") -> dict:
    """The card branding, with one account's overrides applied."""
    brand = dict(config["brand"])
    if account:
        spec = (config.get("accounts") or {}).get(account)
        if spec is None:
            raise ConfigError(f"account '{account}' is not defined in autoupload.toml")
        brand.update(spec.get("brand") or {})
    return brand


def cmd_card(args, env, session) -> int:
    from . import card

    config = settings(args.root, env)
    brand = brand_for(config, args.account)
    if args.style == "dark":
        brand = card.dark(brand)
    for path in (args.image, args.photo):
        if path and not path.is_file():
            raise ConfigError(f"card: file not found: {path}")
    layout = args.layout
    if layout and layout not in card.LAYOUTS:
        raise ConfigError(f"card: --layout must be one of {', '.join(card.LAYOUTS)}")
    if layout == "hook":
        path = card.render_hook(args.out, brand, label=args.label, title=args.title,
                                body=args.body, cue=args.cue or "Swipe", page=args.page,
                                image=args.image)
    elif layout == "steps":
        if not args.step:
            raise ConfigError("card: --layout steps needs at least one --step 'Heading|detail'")
        path = card.render_steps(args.out, brand, label=args.label, title=args.title,
                                 steps=args.step, cue=args.cue, page=args.page)
    elif layout == "compare":
        if not args.dont or len(args.dont) != len(args.do):
            raise ConfigError("card: --layout compare needs matching --dont and --do options")
        path = card.render_compare(args.out, brand, label=args.label, title=args.title,
                                   pairs=list(zip(args.dont, args.do)), dont_word=args.dont_word,
                                   do_word=args.do_word, cue=args.cue, page=args.page)
    elif layout == "number":
        if not args.number:
            raise ConfigError("card: --layout number needs --number")
        path = card.render_number(args.out, brand, label=args.label, number=args.number,
                                  title=args.title, body=args.body, cue=args.cue, page=args.page)
    elif layout == "quote":
        if not args.photo:
            raise ConfigError("card: --layout quote needs --photo (a real photograph)")
        name, _, role = config["brand"]["name"].partition(" | ")
        path = card.render_quote(args.out, brand, title=args.title, photo=args.photo,
                                 name=name, role=role, body=args.body, cue=args.cue)
    else:
        if not (args.title or (args.myth and args.fact)):
            raise ConfigError("card needs --title, or both --myth and --fact")
        if args.icon and args.icon not in card.ICONS:
            raise ConfigError(f"card: --icon must be one of {', '.join(card.ICONS)}")
        path = card.render(
            args.out, brand, label=args.label, title=args.title,
            body=args.body, myth=args.myth, fact=args.fact, image=args.image, icon=args.icon,
            page=args.page, cue=args.cue, myth_word=args.myth_word, fact_word=args.fact_word,
        )
    print(f"Wrote {path}")
    return 0


def cmd_preview(args, env, session) -> int:
    from . import preview

    path = preview.write_preview(args.root, settings(args.root, env), datetime.now(timezone.utc))
    print(f"Wrote {path}")
    return 0


def cmd_insights(args, env, session) -> int:
    from . import insights

    path = insights.write_report(next(iter(make_clients(settings(args.root, env), env, session).values())), args.root, settings(args.root, env))
    print(f"Wrote {path}")
    return 0


def cmd_refresh_token(args, env, session) -> int:
    from . import tokens

    if not (env.get("GH_SECRETS_TOKEN") and env.get("GITHUB_REPOSITORY")) and not args.check_only:
        raise ConfigError(
            "refresh-token stores the new token as a repository secret and needs "
            "GH_SECRETS_TOKEN and GITHUB_REPOSITORY. Use --check-only to test the "
            "refresh without saving."
        )
    token, expires = tokens.refresh_access_token(env, session)
    life = f"valid for about {expires // 86400} days" if expires else "expiry not reported"
    if args.check_only:
        print(f"Token refresh works ({life}); nothing was saved.")
        return 0
    tokens.set_github_secret(env, session, "IG_ACCESS_TOKEN", token)
    print(f"IG_ACCESS_TOKEN secret updated ({life}).")
    return 0


def _post_for(item, account, config, root, base, index, session) -> tuple[Post, str]:
    """The post as one account should see it, using its own versions if any."""
    own_caption = variant_caption(item, account)
    source = item if own_caption is None else replace(item, caption=own_caption)
    caption, comment = compose_caption(source, config, index)
    own_tags = account_hashtags(config, account)
    if own_tags and item.kind != "story":
        # Joined to the caption's last line when that line is already hashtags.
        last = caption.rstrip().rsplit("\n", 1)[-1]
        joiner = " " if last.startswith("#") else "\n\n"
        caption = f"{caption.rstrip()}{joiner}{own_tags}" if caption.strip() else own_tags
    media = []
    for path in item.media:
        chosen = variant(path, account) or path
        url = media_url(base, root, chosen)
        check_reachable(url, session)
        media.append((url, is_video(chosen)))
    return Post(item.kind, media, caption, item.alt, item.location, item.cover), comment


STORY_RETRIES = 2
STORY_RETRY_WAIT = 20


def _story_url(item, root, base, fallback, session) -> str:
    """The full-screen Story picture made by `prepare`, if there is one."""
    from .prepare import story_card_path

    card = story_card_path(root, item)
    if not card.exists():
        return fallback
    url = media_url(base, root, card)
    try:
        check_reachable(url, session)
    except ConfigError:
        return fallback
    return url


def _share_story(client, url: str) -> None:
    """Instagram now and then loses a freshly made Story ("media cannot be
    found"); make it again a couple of times before giving up."""
    for attempt in range(STORY_RETRIES + 1):
        try:
            client.publish(Post("story", [(url, False)]))
            return
        except MediaRejected:
            raise
        except InstagramError:
            if attempt == STORY_RETRIES:
                raise
            _sleep(STORY_RETRY_WAIT)


def _publish_item(item, clients, extra, config, env, session, root, base, index) -> dict:
    """Publish one item everywhere. Returns the log record."""
    targets = [n for n in clients if item.accounts is None or n in item.accounts]
    if not targets:
        raise MediaRejected(f"no configured account matches {item.accounts}")
    # Build (and check the links of) every version before anything goes live.
    posts = {n: _post_for(item, n, config, root, base, index, session) for n in targets}

    warnings = []
    record: dict = {"accounts": {}}
    for position, name in enumerate(targets):
        client = clients[name]
        post, comment = posts[name]
        try:
            media_id = client.publish(post)
        except InstagramError as exc:
            if position == 0:
                raise  # nothing is live yet: keep the item queued and retry
            # Already live on an earlier account; retrying would post it twice.
            warnings.append(f"account {name}: {exc}")
            continue
        try:
            link = client.permalink(media_id)
        except InstagramError:
            link = None  # the post is live; a missing link must not undo that
        record["accounts"][name] = {"media_id": media_id, "permalink": link}
        if position == 0:
            record["media_id"], record["permalink"] = media_id, link
        elif link:
            print(f"  also on account {name}: {link}")
        if comment:
            try:
                client.comment(media_id, comment)
            except InstagramError as exc:
                warnings.append(f"first comment ({name}): {exc}")
        first_url, first_is_video = post.media[0]
        if config["stories"]["repost"] and item.kind in ("image", "carousel") and not first_is_video:
            try:
                own = variant(item.media[0], name) is not None  # its own picture: no card
                url = first_url if own else _story_url(item, root, base, first_url, session)
                _share_story(client, url)
                record["accounts"][name]["story"] = True
                kind = "post picture" if url == first_url else "full-screen picture"
                print(f"  Story on {name}: {kind}")
            except InstagramError as exc:
                warnings.append(f"story ({name}): {exc}")
        page = extra.get(f"facebook:{name}")
        if page and item.crosspost and item.kind != "story":
            try:
                fb = page.publish(post)
                record["accounts"][name]["facebook"] = fb
                print(f"  also on the Facebook Page of {name}: {fb}")
            except InstagramError as exc:
                warnings.append(f"facebook ({name}): {exc}")
    main_post = posts[targets[0]][0]
    if len(clients) == 1:
        only = next(iter(record["accounts"].values()), {})
        if "facebook" in only:
            record["facebook"] = only["facebook"]
        del record["accounts"]
    if item.crosspost and item.kind != "story":
        for name, target in extra.items():
            if ":" in name:
                continue  # a Page that belongs to one account: posted above
            try:
                record[name] = target.publish(main_post)
                print(f"  also on {name}: {record[name]}")
            except InstagramError as exc:
                warnings.append(f"{name}: {exc}")
    if warnings:
        record["warnings"] = warnings
    return record


def cmd_post(args, env, session) -> int:
    root: Path = args.root
    config = settings(root, env)
    now = datetime.now(timezone.utc)
    scheduled = getattr(args, "scheduled", False) and not args.dry_run

    slot = None
    if scheduled:
        slot = schedule.due_slot(config, root, now)
        if slot is None:
            print("No posting slot is due.")
            return 0
        print(f"Slot due: {slot:%a %d %b %H:%M %Z}")
        jitter = float(config["schedule"]["jitter_minutes"])
        if jitter > 0:
            delay = random.uniform(0, jitter * 60)
            print(f"Waiting {delay / 60:.1f} min (jitter).")
            _sleep(delay)

    items = load_queue(root / "queue", config)
    ready = in_posting_order(items, now.astimezone(schedule.timezone_of(config)))
    if not ready:
        print("Nothing to post: the queue is empty or everything is held for a later date.")

    clients = {} if args.dry_run else make_clients(config, env, session)
    extra = {} if args.dry_run else crosspost.targets(config, env, session)
    base = None
    posted = 0
    done: set[str] = set()
    failed: list[str] = []
    warned: list[str] = []
    for item in ready:
        if posted >= args.count:
            break
        if item.problems:
            print(f"SKIP {item.name}: " + "; ".join(item.problems))
            if not args.dry_run:
                archive(item, root / "failed", {"problems": item.problems})
                failed.append(f"**{item.name}**: " + "; ".join(item.problems))
                done.add(item.name)
            continue
        if item.fixes and not args.dry_run:
            print(f"WAIT {item.name}: needs `prepare` first: " + "; ".join(item.fixes))
            continue
        if args.dry_run:
            print(f"Would post: {describe(item)}")
            for fix in item.fixes:
                print(f"  ~ {fix}")
            posted += 1
            continue

        base = base or public_base_url(env)
        try:
            record = _publish_item(
                item, clients, extra, config, env, session, root, base, posted_count(root)
            )
        except MediaRejected as exc:
            print(f"REJECTED {item.name}: {exc}")
            archive(item, root / "failed", {"problems": [str(exc)]})
            failed.append(f"**{item.name}**: {exc}")
            done.add(item.name)
            continue
        archive(item, root / "posted", record)
        done.add(item.name)
        print(f"POSTED {item.name}: {record['permalink'] or record['media_id']}")
        warned += [f"**{item.name}**: {w}" for w in record.get("warnings", [])]
        posted += 1

        # Language versions and other follow-ups go out a few minutes later.
        for extra_item in follow_ups(items, item):
            gap = float(config["schedule"]["followup_minutes"])
            print(f"Waiting {gap:g} min before {extra_item.name}.", flush=True)
            _sleep(gap * 60)
            try:
                record = _publish_item(
                    extra_item, clients, extra, config, env, session, root, base,
                    posted_count(root),
                )
            except InstagramError as exc:
                # Left in the queue: it goes out as an ordinary post next slot.
                print(f"FOLLOW-UP FAILED {extra_item.name}: {exc}")
                warned.append(f"**{extra_item.name}**: not posted, will retry: {exc}")
                continue
            archive(extra_item, root / "posted", record)
            done.add(extra_item.name)
            print(f"POSTED {extra_item.name}: {record['permalink'] or record['media_id']}")
            warned += [f"**{extra_item.name}**: {w}" for w in record.get("warnings", [])]

    if slot is not None:
        schedule.mark_done(root, slot)
    elif getattr(args, "claim_slot", False) and not args.dry_run:
        # Started by an outside clock just before a slot: count this run as
        # that slot, so the scheduled check does not post for it again.
        claimed = schedule.latest_slot(config, now + timedelta(minutes=CLAIM_WINDOW_MINUTES))
        last = schedule.load_state(root).get("last_slot")
        if claimed and (last is None or claimed > datetime.fromisoformat(last)):
            schedule.mark_done(root, claimed)
            print(f"Counted as the {claimed:%a %H:%M %Z} slot.")

    remaining = [i for i in items if i.name not in done]
    usable = [i for i in remaining if not i.problems and not i.follows]
    print(
        f"{posted} {'would be ' if args.dry_run else ''}posted, "
        f"{len(remaining)} left in queue."
    )
    if args.dry_run:
        return 0

    from . import preview

    preview.write_preview(root, config, now)
    if failed:
        notify(
            env, config, session, "Autoupload: items could not be posted",
            "These items were moved to `failed/`:\n\n- " + "\n- ".join(failed),
        )
    if warned:
        notify(
            env, config, session, "Autoupload: posted with warnings",
            "The Instagram post went out, but a follow-up step failed:\n\n- "
            + "\n- ".join(warned),
        )
    threshold = int(config["notify"]["low_queue"])
    if posted and len(usable) < threshold:
        notify(
            env, config, session, "Autoupload: the queue is running low",
            f"{len(usable)} post(s) left in `queue/`. Add more to keep the schedule going.",
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="autoupload", description="Post queued images to Instagram."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="directory containing queue/ (default: current directory)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    post = sub.add_parser("post", help="publish the next item(s) from the queue")
    post.add_argument("--count", type=int, default=1, help="how many posts to publish")
    post.add_argument(
        "--dry-run", action="store_true", help="show what would happen; change nothing"
    )
    post.add_argument(
        "--scheduled",
        action="store_true",
        help="only post if a slot from autoupload.toml has come due",
    )
    post.add_argument(
        "--claim-slot",
        action="store_true",
        help="post now and count it as the slot due within the next 30 minutes",
    )
    post.set_defaults(func=cmd_post)

    prep = sub.add_parser("prepare", help="fix images, draft captions, update QUEUE.md")
    prep.add_argument("--no-ai", action="store_true", help="do not draft captions")
    prep.set_defaults(func=cmd_prepare)

    card = sub.add_parser("card", help="draw a branded graphic card")
    card.add_argument("--out", type=Path, required=True, help="JPEG file to write")
    card.add_argument("--label", required=True, help="small tag, e.g. 'Skincare tip'")
    card.add_argument("--title", default="", help="headline")
    card.add_argument("--body", default="", help="supporting text (text cards only)")
    card.add_argument("--myth", default="", help="myth text (with --fact)")
    card.add_argument("--fact", default="", help="fact text (with --myth)")
    card.add_argument("--image", type=Path, help="picture for the top of the card")
    card.add_argument("--icon", default="", help="faint corner icon on text cards: sun, drop, shield, moon, check, spark")
    card.add_argument("--page", default="", help="slide counter for carousels, e.g. '2 / 5'")
    card.add_argument("--cue", default=None, help="replace the prompt above the footer (e.g. 'Swipe')")
    card.add_argument("--account", default="", help="use this account's footer overrides")
    card.add_argument("--layout", default="", help="special layout: hook, steps, compare, number, quote")
    card.add_argument("--style", default="light", choices=["light", "dark"], help="dark swaps background and text")
    card.add_argument("--step", action="append", default=[], help="steps layout: 'Heading|detail' (repeat)")
    card.add_argument("--dont", action="append", default=[], help="compare layout: what not to do (repeat)")
    card.add_argument("--do", action="append", default=[], help="compare layout: what to do instead (repeat)")
    card.add_argument("--dont-word", default="DON'T", help="compare layout: left column heading")
    card.add_argument("--do-word", default="DO", help="compare layout: right column heading")
    card.add_argument("--number", default="", help="number layout: the large figure")
    card.add_argument("--photo", type=Path, help="quote layout: a real photograph of the speaker")
    card.add_argument("--myth-word", default="MYTH", help="word above the myth (for other languages)")
    card.add_argument("--fact-word", default="FACT", help="word above the fact (for other languages)")
    card.set_defaults(func=cmd_card)

    sub.add_parser("list", help="show the queue and validate it").set_defaults(func=cmd_list)
    sub.add_parser("check", help="verify the credentials").set_defaults(func=cmd_check)
    lookup = sub.add_parser("lookup", help="find an account's user id from its handle")
    lookup.add_argument("handle")
    lookup.set_defaults(func=cmd_lookup)
    sub.add_parser("preview", help="write QUEUE.md").set_defaults(func=cmd_preview)
    sub.add_parser("insights", help="write reports/insights.md").set_defaults(func=cmd_insights)
    refresh = sub.add_parser("refresh-token", help="renew the Instagram access token")
    refresh.add_argument(
        "--check-only", action="store_true", help="test the refresh without saving"
    )
    refresh.set_defaults(func=cmd_refresh_token)

    args = parser.parse_args(argv)
    load_dotenv(args.root / ".env")
    env = dict(os.environ)
    session = requests.Session()
    try:
        return args.func(args, env, session)
    except (ConfigError, InstagramError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        if env.get("GITHUB_ACTIONS") and args.command in ("post", "refresh-token", "insights"):
            try:
                config = load_config(args.root)
            except ConfigError:
                from .config import DEFAULTS as config
            notify(
                env, config, session, f"Autoupload: `{args.command}` failed",
                f"```\n{exc}\n```\nNothing was lost; queued items stay in `queue/` "
                "and are retried on the next run.",
            )
        return 2


if __name__ == "__main__":
    sys.exit(main())
