type Props = {
  title: string;
  milestone: string;
  detail: string;
};

export function PlaceholderTab({ title, milestone, detail }: Props) {
  return (
    <section className="rounded-lg border border-dashed border-noc-line bg-noc-card/70 p-8">
      <p className="text-xs uppercase tracking-[0.16em] text-noc-muted">{milestone}</p>
      <h2 className="mt-2 text-xl font-semibold">{title}</h2>
      <p className="mt-3 max-w-2xl text-sm leading-6 text-noc-muted">{detail}</p>
    </section>
  );
}
