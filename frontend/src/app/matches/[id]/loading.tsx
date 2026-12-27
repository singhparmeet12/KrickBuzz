export default function MatchCentreLoading() {
  return (
    <div className="mx-auto max-w-7xl space-y-4 px-4 py-6 sm:px-6">
      <div className="h-44 w-full animate-pulse rounded-lg bg-[#12171c]" />
      <div className="grid gap-4 lg:grid-cols-[1fr_390px]">
        <div className="h-[460px] w-full animate-pulse rounded-lg bg-[#12171c]" />
        <div className="h-[460px] w-full animate-pulse rounded-lg bg-[#12171c]" />
      </div>
    </div>
  );
}
