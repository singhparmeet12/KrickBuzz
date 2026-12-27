export default function HomeLoading() {
  return (
    <div className="mx-auto max-w-7xl space-y-6 px-4 py-8 sm:px-6">
      <div className="grid items-center gap-6 lg:grid-cols-[0.92fr_1.08fr]">
        <div className="space-y-4">
          <div className="h-6 w-52 animate-pulse rounded bg-[#151a1f]" />
          <div className="h-14 w-full max-w-md animate-pulse rounded bg-[#151a1f]" />
          <div className="h-16 w-full max-w-lg animate-pulse rounded bg-[#12171c]" />
          <div className="flex gap-3">
            <div className="h-10 w-44 animate-pulse rounded-md bg-emerald-950/60" />
            <div className="h-10 w-28 animate-pulse rounded-md bg-[#151a1f]" />
          </div>
        </div>
        <div className="aspect-[16/10] w-full animate-pulse rounded-lg bg-[#0d1115] sm:aspect-[16/9]" />
      </div>
      <div className="h-28 w-full animate-pulse rounded-lg bg-[#12171c]" />
    </div>
  );
}
