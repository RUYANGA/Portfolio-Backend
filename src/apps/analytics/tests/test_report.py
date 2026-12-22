"""The dashboard report: totals, breakdowns and filters."""

from datetime import timedelta

from apps.analytics.models import Hit

from .helpers import ReportCase


class ReportTests(ReportCase):
    def test_requires_staff(self):
        self.assertEqual(self.client.get("/api/admin/analytics/").status_code, 401)

    def test_totals_breakdowns_and_previous_period(self):
        self.hit(duration=30)
        self.hit(path="/book", duration=90)
        self.hit(visitor="v2", session="s2", country="US", city="Austin", referrer="google.com")
        self.hit(kind=Hit.Kind.EVENT, name="cv_download")
        self.hit(ago=timedelta(days=10), visitor="old", session="old")  # previous 7-day period

        data = self.report().json()
        self.assertEqual(data["totals"]["views"], 3)
        self.assertEqual(data["totals"]["visitors"], 2)
        self.assertEqual(data["totals"]["sessions"], 2)
        self.assertEqual(data["totals"]["bounce_rate"], 50.0)
        self.assertEqual(data["totals"]["avg_time"], 60)
        self.assertEqual(data["previous"]["views"], 1)
        self.assertEqual(data["countries"][0]["country"], "RW")
        self.assertEqual(data["cities"], [{"city": "Austin", "country": "US", "views": 1, "visitors": 1}])
        self.assertEqual({s["source"] for s in data["sources"]}, {"Direct", "google.com"})
        self.assertEqual(data["events"], [{"name": "cv_download", "count": 1, "visitors": 1}])
        self.assertEqual(len(data["series"]), 7)
        self.assertEqual(sum(d["views"] for d in data["series"]), 3)
        self.assertEqual(sum(data["hours"]), 3)
        self.assertEqual(data["live"]["visitors"], 0)
        self.assertNotIn("visitor", data["sessions"][0])
        self.assertNotIn("visitor", data["recent"][0])
        self.assertEqual(sum(map(sum, data["heatmap"])), 3)

    def test_live_visitors_and_hourly_today(self):
        self.hit(ago=timedelta(minutes=1), path="/projects")
        data = self.report("?days=1&tz=Bad/Zone").json()
        self.assertEqual(data["live"]["visitors"], 1)
        self.assertEqual(data["live"]["pages"][0]["path"], "/projects")
        self.assertNotIn("session", data["live"]["pages"][0])
        self.assertEqual(len(data["series"]), 24)


class AdvancedReportTests(ReportCase):
    """Visit-based figures: filters, engagement, funnel, sections, links and journeys."""

    def setUp(self):
        super().setUp()
        # Visit A: LinkedIn, Rwanda, home -> project page, scrolled, opened the résumé and wrote.
        self.hit(session="a", visitor="va", source="linkedin", scroll=90, duration=40, returning=True)
        self.hit(session="a", visitor="va", path="/projects/x", ago=timedelta(minutes=50))
        for name, target in [("section", "projects"), ("cv_download", ""), ("contact", ""), ("outbound", "github.com")]:
            self.hit(session="a", visitor="va", kind=Hit.Kind.EVENT, name=name, target=target)
        # Visit B: Google, US, one page, left quickly.
        self.hit(session="b", visitor="vb", country="US", referrer="google.com", scroll=20, duration=5)
        # Visit C: direct, Rwanda, mobile, read the home page for a while.
        self.hit(session="c", visitor="vc", device="Mobile", scroll=60, duration=50)
        self.hit(session="c", visitor="vc", kind=Hit.Kind.EVENT, name="section", target="about")

    def test_engagement_returning_and_funnel(self):
        data = self.report().json()
        self.assertEqual(data["totals"]["sessions"], 3)
        self.assertEqual(data["totals"]["engagement_rate"], 66.7)  # A and C
        self.assertEqual(data["visitor_types"], {"new": 2, "returning": 1})
        funnel = {step["key"]: step["sessions"] for step in data["funnel"]}
        self.assertEqual(funnel, {"visited": 3, "engaged": 2, "explored": 1, "action": 1, "contact": 1})

    def test_sources_are_counted_once_per_visit(self):
        sources = {s["source"]: s for s in self.report().json()["sources"]}
        self.assertEqual(sources["linkedin"]["sessions"], 1)  # its second page isn't "Direct"
        self.assertEqual(sources["Direct"]["sessions"], 1)
        self.assertEqual(sources["google.com"]["engagement_rate"], 0)

    def test_sections_scroll_links_and_entry_exit(self):
        data = self.report().json()
        reached = {r["section"]: r["sessions"] for r in data["sections"]["reached"]}
        self.assertEqual((data["sections"]["home_visits"], reached["projects"], reached["about"]), (3, 1, 1))
        depth = {d["depth"]: d["share"] for d in data["sections"]["scroll_depth"]}
        self.assertEqual((depth[25], depth[75]), (66.7, 33.3))
        self.assertEqual(data["outbound"], [{"target": "github.com", "clicks": 1, "visitors": 1}])
        pages = {p["path"]: p for p in data["pages"]}
        self.assertEqual((pages["/"]["entries"], pages["/projects/x"]["exits"]), (3, 1))

    def test_filters_keep_whole_visits(self):
        data = self.report("?days=7&country=RW").json()
        self.assertEqual(data["totals"]["sessions"], 2)
        self.assertEqual(data["filters"], {"country": "RW"})
        self.assertEqual(self.report("?days=7&source=google.com").json()["totals"]["views"], 1)
        by_page = self.report("?days=7&page=/projects/x").json()
        self.assertEqual(by_page["totals"]["sessions"], 1)
        self.assertEqual(by_page["totals"]["views"], 2)  # the whole visit, not only that page
        self.assertEqual(self.report("?days=7&device=Mobile").json()["totals"]["sessions"], 1)

    def test_journeys_list_steps_in_order(self):
        journey = next(s for s in self.report().json()["sessions"] if s["source"] == "linkedin")
        self.assertEqual(journey["pages"], 2)
        self.assertTrue(journey["returning"])
        self.assertEqual(journey["steps"][0]["path"], "/")
        self.assertIn("contact", [step["name"] for step in journey["steps"]])
