"""Synthetic demo help center (NOT Brilliant Directories content) so evals run offline and reproducibly.
Replace/extend with real cases after crawling the real sitemap (see evaluation/README)."""
import httpx
from tests.conftest import page, BASE

def _p(t, b, c=("General", "Misc"), img=None): return page(t, b, c, img)

PAGES = {
 "/a/logo": _p("How to change your website logo", "<h2>Upload a logo</h2><p>Open Design Settings, choose Logo, then click Upload New Logo.</p><ol><li>Select a PNG file</li><li>Click Save Changes</li></ol>", ("Design","Branding"), "logo-upload-button"),
 "/a/stripe": _p("Connect Stripe payment gateway", "<h2>Set up Stripe</h2><p>Go to Admin, Payment Gateways, and paste your Stripe API key.</p><h2>Refunds</h2><p>Refunds for membership subscriptions are issued from the Billing tab within 30 days of purchase.</p>", ("Payments","Gateways")),
 "/a/search": _p("Configure search filters", "<h2>Search filters</h2><p>Enable the Category filter and Location filter under Search Settings.</p><table><tr><th>Filter</th><th>Available</th></tr><tr><td>Category</td><td>Yes</td></tr><tr><td>Price range</td><td>No</td></tr></table>", ("Search","Filters")),
 "/a/customfields": _p("Custom fields for listings", "<h2>Create custom fields</h2><p>Custom fields let you add attributes such as Brand or Color to listings. Custom fields can be used as search filters after enabling Searchable.</p>", ("Search","Filters")),
 "/a/mobile": _p("Mobile responsive layout", "<h2>Mobile settings</h2><p>Turn on Responsive Mode in Design Settings. The mobile menu style is chosen under Mobile Menu.</p>", ("Design","Mobile")),
 "/a/emailnotify": _p("Email notifications for new members", "<h2>Welcome email</h2><p>Edit the Welcome Email template under Email Templates and toggle Send on Signup.</p>", ("Email","Templates")),
 "/a/cancel": _p("Cancel a membership plan", "<h2>Cancel a plan</h2><p>Members can cancel from My Account, Subscriptions, Cancel Plan. Cancellation stops renewal but does not refund the current period.</p>", ("Billing","Plans")),
 "/a/coupons": _p("Create discount coupons", "<h2>Coupons</h2><p>Go to Marketing, Coupons, and click Add Coupon. Set the percent discount and expiry date.</p>", ("Marketing","Coupons")),
 "/a/seo": _p("Edit SEO meta titles", "<h2>Meta titles</h2><p>Open SEO Settings and edit the Meta Title field for each page. Titles over 60 characters may be truncated.</p>", ("SEO","Settings")),
 "/a/domain": _p("Connect a custom domain", "<h2>Domain setup</h2><p>Point the A record of your domain to the server IP shown in Domain Settings, then click Verify. DNS changes can take 24 hours.</p>", ("Hosting","Domains")),
 "/a/backup": _p("Restore a site backup", "<h2>Restore</h2><p>Backups are kept for 14 days. Choose a backup under Tools, Backups and click Restore.</p>", ("Tools","Backups"), "restore-backup-dialog"),
 "/a/roles": _p("User roles and permissions", "<h2>Roles</h2><p>Assign the Editor role to allow content changes without access to billing.</p>", ("Users","Roles")),
}

def transport(pages=PAGES):
    def h(req: httpx.Request):
        p = req.url.path
        if p == "/robots.txt": return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if p == "/sitemap.xml":
            body = "".join(f"<url><loc>{BASE}{k}</loc><lastmod>2026-01-01</lastmod></url>" for k in pages)
            return httpx.Response(200, text=f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>')
        return httpx.Response(200, text=pages[p]) if p in pages else httpx.Response(404)
    return httpx.MockTransport(h)
