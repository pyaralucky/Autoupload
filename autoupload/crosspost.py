"""Optional cross-posting of a published item to a Facebook Page and Threads.

Cross-posting is best effort: the Instagram post is already live, so a
failure here is reported but never fails the run.
"""

from __future__ import annotations

import json

from .instagram import (DEFAULT_API_VERSION, IMAGE_TIMEOUT, VIDEO_TIMEOUT, GraphAPI,
                        InstagramError, Post)

THREADS_TEXT_LIMIT = 500


class FacebookPage(GraphAPI):
    def __init__(self, page_id: str, access_token: str, *, api_version=DEFAULT_API_VERSION,
                 user_token: bool = False, **kw):
        super().__init__(f"https://graph.facebook.com/{api_version}", access_token, **kw)
        self.page_id = page_id
        self.api_version = api_version
        # With a user token (the Instagram one, when it carries Page permissions)
        # the Page's own token is looked up the first time it is needed.
        self._user_token = user_token

    def _page_token(self) -> None:
        if self._user_token:
            token = self.call("GET", self.page_id, fields="access_token").get("access_token")
            if not token:
                raise InstagramError(
                    f"Facebook Page {self.page_id}: the token has no access to this Page "
                    "(it needs pages_show_list and pages_manage_posts for it)"
                )
            self._headers = {"Authorization": f"Bearer {token}"}
            self._user_token = False

    def publish(self, post: Post) -> str:
        """Returns a link to the new Page post."""
        self._page_token()
        images = [url for url, video in post.media if not video]
        videos = [url for url, video in post.media if video]
        if post.kind == "reel" or (videos and not images):
            try:
                return self._reel(videos[0], post.caption)
            except InstagramError:
                # Not every Page can post Reels through the API: post an ordinary video.
                body = self.call(
                    "POST", f"{self.page_id}/videos", file_url=videos[0], description=post.caption
                )
                return f"https://www.facebook.com/{body['id']}"
        if len(images) == 1:
            body = self.call(
                "POST", f"{self.page_id}/photos", url=images[0], message=post.caption
            )
            return f"https://www.facebook.com/{body.get('post_id') or body['id']}"
        # Several photos: upload each unpublished, then attach them to one post.
        attached = {}
        for index, url in enumerate(images):
            photo = self.call("POST", f"{self.page_id}/photos", url=url, published="false")
            attached[f"attached_media[{index}]"] = json.dumps({"media_fbid": photo["id"]})
        body = self.call("POST", f"{self.page_id}/feed", message=post.caption, **attached)
        return f"https://www.facebook.com/{body['id']}"

    def _reel(self, video_url: str, caption: str) -> str:
        """Publish a Facebook Reel: start an upload, hand Facebook the file's URL, finish."""
        video_id = self.call("POST", f"{self.page_id}/video_reels", upload_phase="start")["video_id"]
        try:
            resp = self._session.request(
                "POST", f"https://rupload.facebook.com/video-upload/{self.api_version}/{video_id}",
                headers={"Authorization": self._headers["Authorization"].replace("Bearer", "OAuth"),
                         "file_url": video_url},
                timeout=120,
            )
        except Exception as exc:
            raise InstagramError(f"Facebook Reel upload: network error: {exc}") from exc
        if resp.status_code >= 400:
            raise InstagramError(f"Facebook Reel upload failed (HTTP {resp.status_code})")
        self.call("POST", f"{self.page_id}/video_reels", upload_phase="finish",
                  video_id=video_id, video_state="PUBLISHED", description=caption)
        return f"https://www.facebook.com/reel/{video_id}"


class Threads(GraphAPI):
    def __init__(self, user_id: str, access_token: str, **kw):
        super().__init__("https://graph.threads.net/v1.0", access_token, **kw)
        self.user_id = user_id

    def publish(self, post: Post) -> str:
        """Returns a link to the new thread (or its id if no link is available)."""
        text = post.caption
        if len(text) > THREADS_TEXT_LIMIT:
            text = text[: THREADS_TEXT_LIMIT - 1].rstrip() + "…"
        if len(post.media) > 1:
            children = [
                self._container(url, video, is_carousel_item="true")
                for url, video in post.media
            ]
            container = self._create(
                False, media_type="CAROUSEL", children=",".join(children), text=text
            )
        else:
            url, video = post.media[0]
            container = self._container(url, video, text=text)
        thread = self.call(
            "POST", f"{self.user_id}/threads_publish", creation_id=container
        )["id"]
        try:
            return self.call("GET", thread, fields="permalink").get("permalink") or thread
        except Exception:
            return thread

    def _container(self, url: str, video: bool, **params: str) -> str:
        if video:
            return self._create(True, media_type="VIDEO", video_url=url, **params)
        return self._create(False, media_type="IMAGE", image_url=url, **params)

    def _create(self, video: bool, **params: str) -> str:
        container = self.call("POST", f"{self.user_id}/threads", **params)["id"]
        self.wait_until_ready(
            container,
            fields="status,error_message",
            status_key="status",
            timeout=VIDEO_TIMEOUT if video else IMAGE_TIMEOUT,
        )
        return container


def targets(config: dict, env: dict, session) -> dict:
    """Enabled cross-post destinations that also have credentials."""
    out = {}
    wanted = config["crosspost"]
    if wanted["facebook"] and env.get("FB_PAGE_ID") and env.get("FB_PAGE_ACCESS_TOKEN"):
        out["facebook"] = FacebookPage(
            env["FB_PAGE_ID"],
            env["FB_PAGE_ACCESS_TOKEN"],
            api_version=env.get("IG_API_VERSION") or DEFAULT_API_VERSION,
            session=session,
        )
    # A Facebook Page per Instagram account: [accounts.NAME] facebook_page_id = "...".
    # The Page token comes from facebook_token_secret if set, otherwise it is looked
    # up with the Instagram token (which then needs Page permissions).
    if wanted["facebook"]:
        for name, spec in (config.get("accounts") or {}).items():
            page = str(spec.get("facebook_page_id") or "")
            if not page:
                continue
            secret = spec.get("facebook_token_secret")
            token = env.get(secret) if secret else env.get(spec.get("token_secret", "IG_ACCESS_TOKEN"))
            if token:
                out[f"facebook:{name}"] = FacebookPage(
                    page, token, user_token=not secret,
                    api_version=env.get("IG_API_VERSION") or DEFAULT_API_VERSION, session=session,
                )
    if wanted["threads"] and env.get("THREADS_USER_ID") and env.get("THREADS_ACCESS_TOKEN"):
        out["threads"] = Threads(
            env["THREADS_USER_ID"], env["THREADS_ACCESS_TOKEN"], session=session
        )
    return out
