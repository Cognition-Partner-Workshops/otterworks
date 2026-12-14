import { Link } from "react-router-dom";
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
  return (
    <main className="min-h-screen bg-[#f5f5f5] text-gray-800">
      <ConceptBanner />
      <header className="flex flex-wrap items-center gap-x-10 gap-y-3 bg-[#00003d] px-5 py-4 text-white sm:px-10">
        <Link to="/" aria-label="GE Aerospace Document Center home">
          <BrandLockup />
        </Link>
        <nav aria-label="Product navigation" className="brand-nav hidden items-center gap-8 text-[17px] md:flex">
          <span aria-current="page" className="shrink-0 border-b border-white pb-0.5 text-white">
            Document Center
          </span>
          <a href="/admin/" className="shrink-0 text-white/85 hover:text-white">
            Operations Console
          </a>
          <span className="shrink-0 text-white/85">Help</span>
        </nav>
        <nav className="ml-auto flex items-center gap-2">
          <a
            href="/login"
            className="rounded-[22px] border border-white bg-transparent px-6 py-2 text-sm font-medium text-white transition hover:bg-white/10"
          >
            Sign In
          </a>
          <a
            href="/register"
            className="rounded-[22px] border border-white bg-white px-6 py-2 text-sm font-medium text-[#00003d] transition hover:bg-white/90"
          >
            Create Account
          </a>
        </nav>
      </header>
      {/* Hero: generated sky texture, not a photograph */}
      <section className="hero-sky flex min-h-[560px] flex-col text-white lg:min-h-[calc(100vh-7rem)]">
        <div className="grid flex-1 grid-cols-1 items-end gap-10 px-5 pb-12 pt-8 sm:px-10 lg:grid-cols-[1fr_minmax(320px,380px)] lg:gap-16 lg:pb-16">
          <div>
            <h1 className="brand-nav mb-5 text-base font-normal uppercase text-white/90">
              Document Center
            </h1>
            <p className="hero-display max-w-4xl text-white">
              Every engine record, ready for flight
            </p>
            <p className="mt-6 max-w-2xl text-lg leading-relaxed text-white/90">
              {COMPANY.tagline}. Secure file storage, collaborative documents and
              enterprise search under a single audit trail.
            </p>
          </div>
          <div className="rounded-[8px] bg-white p-6 text-gray-800 shadow-xl">
            <h2 className="mb-5 text-xl font-medium text-[#00003d]">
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
            <p key={paragraph.slice(0, 32)} className="text-base text-gray-600 leading-relaxed">
              {paragraph}
            </p>
          ))}
        </div>
      </Section>

      {/* Products */}
      <Section id="products" title="Products" alt>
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
          <h3 className="text-sm font-semibold text-[#00003d]">{leader.name}</h3>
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
      <Section id="press" title="Internal Updates">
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
      <div className="max-w-6xl mx-auto px-4 py-14">
        <h2 className="mb-3 text-center text-4xl font-light tracking-tight text-[#00003d]">{title}</h2>
        <div className="w-10 h-0.5 bg-accent-500 mx-auto mb-8" />
        {children}
      </div>
    </section>
  );
}

function Card({ title, body }: Readonly<{ title: string; body: string }>) {
  return (
    <div className="p-5 bg-white rounded border border-gray-300">
      <h3 className="mb-1.5 text-lg font-medium text-[#00003d]">{title}</h3>
      <p className="text-sm text-gray-600 leading-relaxed">{body}</p>
    </div>
  );
}
