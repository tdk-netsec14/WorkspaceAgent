interface Props {
  searchLabel: string;
  placeholder: string;
  filterLabel: string;
  search: string;
  filter: string;
  options: readonly {
    value: string;
    label: string;
  }[];
  onSearch: (value: string) => void;
  onFilter: (value: string) => void;
  shown: number;
  total: number;
  noun: "proposals" | "workflows";
  busy: boolean;
}

export default function PageFilters({
  searchLabel,
  placeholder,
  filterLabel,
  search,
  filter,
  options,
  onSearch,
  onFilter,
  shown,
  total,
  noun,
  busy,
}: Props) {
  return (
    <div className="page-filters">
      <div className="page-filter-fields">
        <label>
          {searchLabel}

          <input
            type="search"
            value={search}
            placeholder={placeholder}
            maxLength={200}
            autoComplete="off"
            disabled={busy}
            onChange={event => onSearch(event.target.value)}
          />
        </label>

        <label>
          {filterLabel}

          <select
            value={filter}
            disabled={busy}
            onChange={event => onFilter(event.target.value)}
          >
            {options.map(option => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="page-filter-footer">
        <p className="metadata" aria-live="polite">
          Matching {noun} on this page: {shown} of {total}
        </p>

        <button
          type="button"
          disabled={busy || (search === "" && filter === "all")}
          onClick={() => {
            onSearch("");
            onFilter("all");
          }}
        >
          Clear filters
        </button>
      </div>
    </div>
  );
}