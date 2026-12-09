"""The landing page's journeys (D27): fictional starting points, one click to a preview."""

from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict


class Example(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str
    from_label: str  # who this is, in a few words
    goal: str
    skills: str
    years: int

    @property
    def query_href(self) -> str:
        return "/?" + urlencode({"goal": self.goal, "skills": self.skills, "years": self.years})

    @property
    def href(self) -> str:
        return f"{self.query_href}#bridge"


class Journey(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    label: str
    pitch: str
    examples: tuple[Example, ...]


JOURNEYS: tuple[Journey, ...] = (
    Journey(
        id="switch",
        label="Switch stacks",
        pitch="Keep what you know. See what carries over and what is truly new.",
        examples=(
            Example(
                title="PHP to Go",
                from_label="Laravel developer, 6 years",
                goal="Move to Go for backend services: REST APIs, PostgreSQL, Docker.",
                skills="PHP, Laravel, MySQL, Docker",
                years=6,
            ),
            Example(
                title="React to SwiftUI",
                from_label="Web frontend developer, 4 years",
                goal="Switch to native iOS: Swift and SwiftUI apps on the App Store.",
                skills="JavaScript, TypeScript, React.js, CSS",
                years=4,
            ),
        ),
    ),
    Journey(
        id="role",
        label="Next role",
        pitch="Paste a job post. Get the must-haves, the bonuses and the hours between you.",
        examples=(
            Example(
                title="Shopify developer",
                from_label="WordPress developer, 5 years",
                goal=(
                    "Shopify developer: build Online Store 2.0 themes in Liquid, "
                    "work with the Shopify CLI and the Storefront API."
                ),
                skills="WordPress, PHP, HTML, CSS, JavaScript",
                years=5,
            ),
            Example(
                title="Android engineer",
                from_label="Java backend developer, 7 years",
                goal="Android engineer: Kotlin, Jetpack Compose, Coroutines, Room.",
                skills="Java, Spring Boot, SQL, Git",
                years=7,
            ),
        ),
    ),
    Journey(
        id="project",
        label="New project",
        pitch="Have an idea in a stack you don't know yet? Get the path to build it.",
        examples=(
            Example(
                title="A game in Unity",
                from_label="Node.js developer, 3 years",
                goal="Build a small multiplayer game prototype in Unity with C#.",
                skills="JavaScript, Node.js, TypeScript",
                years=3,
            ),
            Example(
                title="An AI assistant",
                from_label="Python developer, 4 years",
                goal="Build an AI assistant with the Claude API, RAG and FastAPI.",
                skills="Python, Django, PostgreSQL",
                years=4,
            ),
        ),
    ),
    Journey(
        id="beyond",
        label="Beyond your level",
        pitch="Imagine the engineer you want to be in a few years, and start today.",
        examples=(
            Example(
                title="Platform engineer",
                from_label="Python developer, 5 years",
                goal=(
                    "Senior platform engineer: Kubernetes, Terraform, Golang, "
                    "Prometheus and Grafana, site reliability engineering."
                ),
                skills="Python, Docker, AWS, Linux",
                years=5,
            ),
            Example(
                title="Staff ML engineer",
                from_label="Data analyst, 3 years",
                goal="Staff ML engineer: PyTorch, MLOps, Kubernetes, LLM fine-tuning.",
                skills="Python, SQL, Pandas",
                years=3,
            ),
        ),
    ),
)
