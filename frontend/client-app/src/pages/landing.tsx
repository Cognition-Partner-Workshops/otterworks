import { type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Search } from "lucide-react";
import { Footer } from "@/components/layout/footer";
import { ConceptBanner } from "@/components/layout/concept-banner";
import { BrandLockup } from "@/components/ui/brand-lockup";
import { SignInForm } from "@/components/auth/sign-in-form";
import {
  COMPANY,
  FOUNDING_STORY,
  LEADERSHIP,
  DEPARTMENTS,
  PRODUCTS,
  PRESS_RELEASES,
  CAREERS,
} from "@/lib/corporate";

export default function Home() {
  const navigate = useNavigate();

  const handleSearch = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const q = String(new FormData(e.currentTarget).get("q") ?? "").trim();
    const target = q ? `/search?q=${encodeURIComponent(q)}` : "/search";
    navigate(localStorage.getItem("otter_access_token") ? target : "/login");
  };

  return (
    <main className="min-h-screen bg-[#f5f5f5] text-gray-800">
      <ConceptBanner />
      <header className="border-b border-[#ddd] bg-white">
        <div className="mx-auto flex min-h-20 max-w-7xl flex-wrap items-center gap-x-6 gap-y-3 px-4 py-3">
          <Link to="/" aria-label="CDW Document Center home" className="shrink-0">
            <BrandLockup />
          </Link>
          <form
            role="search"
            onSubmit={handleSearch}
            className="relative order-last w-full min-w-0 md:order-none md:w-auto md:flex-1"
          >
            <input
              type="search"
              name="q"
              aria-label="Search documents"
              placeholder="What can we help you find today?"
              className="h-12 w-full rounded-full border border-transparent bg-[#f3f2f2] pl-5 pr-12 text-base text-[#150404] placeholder:text-gray-600 focus:border-[#150404] focus:bg-white focus:outline-none"
            />
            <button
              type="submit"
              aria-label="Search"
              className="absolute right-4 top-1/2 -translate-y-1/2 text-gray-600 hover:text-[#150404]"
            >
              <Search size={18} />
            </button>
          </form>
          <nav className="ml-auto flex items-center gap-2">
            <a
              href="/login"
              className="border border-otter-600 text-base transition hover:bg-otter-50"
            >
              Sign In
            </a>
            <a
              href="/register"
              className="bg-otter-600 text-base text-white transition hover:bg-otter-700"
            >
              Create Account
            </a>
          </nav>
        </div>
        <nav aria-label="Product navigation" className="border-t border-[#ddd]">
          <div className="mx-auto flex h-12 max-w-7xl items-stretch gap-6 overflow-x-auto px-4 text-base">
            <span aria-current="page" className="flex shrink-0 items-center border-b-2 border-[#cc0000] font-semibold text-[#150404]">
              Document Center
            </span>
            <a href="/admin/" className="flex shrink-0 items-center text-[#150404] hover:text-[#cc0000]">
              Operations Console
            </a>
            <span className="flex shrink-0 items-center text-[#150404]">Solutions</span>
            <span className="flex shrink-0 items-center text-[#150404]">Services</span>
            <span className="flex shrink-0 items-center text-[#150404]">Insights</span>
          </div>
        </nav>
      </header>

      {/* Hero */}
      <section className="brand-gradient text-white">
        <div className="mx-auto grid max-w-7xl grid-cols-1 items-center gap-10 px-4 py-12 md:grid-cols-[1fr_minmax(280px,380px)] md:gap-16 md:py-14">
          <div className="py-2">
            <h1 className="mb-5 font-display text-[32px] leading-tight text-white sm:text-[40px]">
              Document Center
            </h1>
            <p className="max-w-2xl text-lg leading-relaxed text-white">
              {COMPANY.tagline}. Secure file storage, collaborative documents and
              enterprise search under a single audit trail.
            </p>
            <a
              href="/register"
              className="mt-7 inline-block bg-accent-500 text-base text-white transition hover:bg-accent-600"
            >
              Create Account
            </a>
          </div>
          <div className="rounded-[8px] bg-white p-6 text-gray-800 shadow-lg">
            <h2 className="mb-5 text-xl font-semibold text-[#150404]">
              Sign in to your account
            </h2>
            <SignInForm idPrefix="landing-" />
          </div>
        </div>
      </section>

      {/* Our Story */}
      <Section id="story" title="Our Story">
        <div className="max-w-3xl mx-auto space-y-4">
          {FOUNDING_STORY.map((paragraph) => (
            <p key={paragraph.slice(0, 32)} className="text-sm text-gray-600 leading-relaxed">
              {paragraph}
            </p>
          ))}
        </div>
      </Section>

      {/* Products */}
      <Section id="products" title="Solutions" alt>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {PRODUCTS.map((product) => (
            <Card key={product.name} title={product.name} body={product.description} />
          ))}
        </div>
      </Section>

      {/* Leadership */}
      <Section id="leadership" title="Leadership">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {LEADERSHIP.map((leader) => (
            <div key={leader.name} className="p-5 bg-white rounded border border-gray-300">
              <div className="w-10 h-10 rounded-full bg-otter-600 text-white flex items-center justify-center text-sm font-semibold mb-3">
                {leader.name.split(" ").map((part) => part[0]).join("")}
              </div>
          <h3 className="text-sm font-semibold text-[#150404]">{leader.name}</h3>
              <p className="text-xs uppercase tracking-wider text-accent-600 mb-2">
                {leader.title}
              </p>
              <p className="text-xs text-gray-500 leading-relaxed">{leader.bio}</p>
            </div>
          ))}
        </div>
      </Section>

      {/* Departments */}
      <Section id="departments" title="Departments" alt>
        <div className="overflow-x-auto">
          <table className="w-full bg-white border border-gray-300 text-sm">
            <thead>
              <tr className="bg-otter-50 text-left">
                <th className="px-4 py-2 border-b border-gray-300 text-xs uppercase tracking-wider text-gray-600">
                  Department
                </th>
                <th className="px-4 py-2 border-b border-gray-300 text-xs uppercase tracking-wider text-gray-600">
                  Charter
                </th>
              </tr>
            </thead>
            <tbody>
              {DEPARTMENTS.map((dept) => (
                <tr key={dept.name} className="border-b border-gray-200 last:border-b-0">
                  <td className="px-4 py-2 font-medium text-gray-900 whitespace-nowrap">
                    {dept.name}
                  </td>
                  <td className="px-4 py-2 text-gray-600">{dept.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>

      {/* Internal updates */}
      <Section id="press" title="Insights">
        <ul className="max-w-3xl mx-auto divide-y divide-gray-200 bg-white border border-gray-300 rounded">
          {PRESS_RELEASES.map((release) => (
            <li key={release.title} className="px-5 py-3">
              <p className="text-xs uppercase tracking-wider text-gray-400">
                {release.date}
              </p>
              <p className="text-sm font-medium text-gray-900">{release.title}</p>
            </li>
          ))}
        </ul>
      </Section>

      {/* Careers */}
      <Section id="careers" title="Careers" alt>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {CAREERS.map((job) => (
            <div
              key={job.role}
              className="p-4 bg-white rounded border border-gray-300 flex items-center justify-between gap-4"
            >
              <div>
                <h3 className="text-sm font-semibold text-gray-900">{job.role}</h3>
                <p className="text-xs text-gray-500">
                  {job.team} · {job.location}
                </p>
              </div>
              <span className="text-xs font-medium text-otter-600 border border-otter-600 rounded px-3 py-1 whitespace-nowrap">
                Open
              </span>
            </div>
          ))}
        </div>
      </Section>

      <div className="bg-white border-t border-gray-300 py-6 text-center">
        <p className="text-xs text-gray-400">
          {COMPANY.name} · Headquartered at {COMPANY.headquarters} · Founded{" "}
          {COMPANY.founded}
        </p>
      </div>

      <Footer />
    </main>
  );
}

function Section({
  id,
  title,
  alt = false,
  children,
}: Readonly<{
  id: string;
  title: string;
  alt?: boolean;
  children: React.ReactNode;
}>) {
  return (
    <section id={id} className={alt ? "bg-white" : "bg-otter-50"}>
      <div className="max-w-7xl mx-auto px-4 py-14">
        <h2 className="mb-2 text-center text-2xl font-semibold text-[#150404]">{title}</h2>
        <div className="w-10 h-0.5 bg-accent-500 mx-auto mb-8" />
        {children}
      </div>
    </section>
  );
}

function Card({ title, body }: Readonly<{ title: string; body: string }>) {
  return (
    <div className="p-5 bg-white rounded border border-gray-300">
      <h3 className="mb-1.5 text-sm font-semibold text-[#150404]">{title}</h3>
      <p className="text-xs text-gray-500 leading-relaxed">{body}</p>
    </div>
  );
}
