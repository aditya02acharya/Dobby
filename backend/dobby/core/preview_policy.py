"""What a page made by a model may do when Dobby shows it. The browser check opens it under the
same rules, so that a page which passes the check also works for whoever looks at it.
"""

FRAME = "allow-scripts allow-forms allow-modals"
"""The `sandbox` attribute of the frame. Never `allow-same-origin`: the page could then reach Dobby
as the person who looks at it. What a page keeps in the browser is held in memory instead, by
`dobby/deliverables/preview.js`. The web app writes the same words in `SiteSheet.tsx`."""


def policy(own: str) -> str:
    """The Content-Security-Policy of a page whose files are at `own`, such as "http://host/x/".

    The page may use its own files. It cannot reach Dobby, the network or the page around it.
    """
    return "; ".join(
        [
            f"sandbox {FRAME}",
            "default-src 'none'",
            f"script-src {own} 'unsafe-inline' 'unsafe-eval' blob:",
            f"style-src {own} 'unsafe-inline'",
            f"img-src {own} data: blob:",
            f"font-src {own} data:",
            f"media-src {own} data: blob:",
            f"connect-src {own}",
            "worker-src blob:",
            "form-action 'none'",
            "base-uri 'none'",
            "frame-ancestors 'self'",
        ]
    )
