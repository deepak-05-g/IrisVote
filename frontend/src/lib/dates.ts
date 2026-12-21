// SQLite timestamps are UTC but the driver returns them without an offset.
export const formatDate = (value: string) => new Date(/Z|[+-]\d\d:\d\d$/.test(value) ? value : value + "Z").toLocaleString();
