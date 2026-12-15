function matchPhenotypeOptions(options, input) {
  const query = input.trim().toLowerCase();
  if (!query) return options.slice(0, 8);

  const exact = [];
  const prefixes = [];
  const partial = [];
  for (const option of options) {
    const label = option.text.toLowerCase();
    const code = option.value.toLowerCase();
    if (label === query || code === query) {
      exact.push(option);
    } else if (label.startsWith(query) || code.startsWith(query)) {
      prefixes.push(option);
    } else if (label.includes(query) || code.includes(query)) {
      partial.push(option);
    }
  }
  prefixes.sort((first, second) => first.text.length - second.text.length);
  return exact.concat(prefixes, partial).slice(0, 8);
}
