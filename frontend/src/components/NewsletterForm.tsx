"use client";

export function NewsletterForm() {
  return (
    <form
      className="flex gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        const form = e.currentTarget;
        const email = (form.elements.namedItem("email") as HTMLInputElement)?.value;
        if (email) alert(`Subscribed: ${email}`);
        form.reset();
      }}
    >
      <input
        name="email"
        aria-label="Email address"
        type="email"
        placeholder="Email address"
        required
        className="flex-1 min-w-0 bg-white text-slate-800 placeholder:text-slate-500 px-4 py-2.5 rounded-xl text-[13px] border border-slate-300 focus:outline-none focus:border-primary focus:ring-2 focus:ring-primary/20 transition-colors"
      />
      <button
        type="submit"
        className="bg-primary text-white min-w-11 min-h-11 px-3 py-2.5 rounded-xl hover:bg-primary-dark focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary transition-colors cursor-pointer"
        aria-label="Subscribe"
      >
        <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 20 16">
          <path d="M18 0H2a2 2 0 00-2 2v12a2 2 0 002 2h16a2 2 0 002-2V2a2 2 0 00-2-2zm0 4l-8 5-8-5V2l8 5 8-5v2z" />
        </svg>
      </button>
    </form>
  );
}
