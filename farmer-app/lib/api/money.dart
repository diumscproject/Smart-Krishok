/// Money handling for Smart Krishok.
///
/// The backend serialises money as strings such as `"1350.00"` (BDT). We never parse money
/// into a `double`: amounts are held as an exact whole number of paisa (1/100 taka) and
/// formatted back to text for display.
class Money implements Comparable<Money> {
  /// Exact amount in paisa (100 paisa = 1 taka).
  final int paisa;

  const Money.paisa(this.paisa);

  static const zero = Money.paisa(0);

  /// Parses a backend money string like `"1350.00"`, `"1350"`, `"-12.5"`.
  /// Throws [FormatException] for anything that is not a plain decimal number with at most
  /// two decimal places.
  factory Money.parse(String text) {
    final s = text.trim();
    final m = RegExp(r'^([+-]?)(\d*)(?:\.(\d{0,2}))?$').firstMatch(s);
    if (m == null || ((m.group(2) ?? '').isEmpty && (m.group(3) ?? '').isEmpty)) {
      throw FormatException('Not a money amount', text);
    }
    final negative = m.group(1) == '-';
    final whole = int.parse((m.group(2) ?? '').isEmpty ? '0' : m.group(2)!);
    final frac = (m.group(3) ?? '').padRight(2, '0');
    final value = whole * 100 + int.parse(frac.isEmpty ? '0' : frac);
    return Money.paisa(negative ? -value : value);
  }

  /// Like [Money.parse] but returns null for null or malformed input.
  static Money? tryParse(Object? value) {
    if (value == null) return null;
    try {
      return Money.parse(value.toString());
    } on FormatException {
      return null;
    }
  }

  Money operator +(Money other) => Money.paisa(paisa + other.paisa);
  Money operator -(Money other) => Money.paisa(paisa - other.paisa);
  Money times(int quantity) => Money.paisa(paisa * quantity);
  bool operator <(Money other) => paisa < other.paisa;
  bool operator >(Money other) => paisa > other.paisa;
  bool operator <=(Money other) => paisa <= other.paisa;
  bool operator >=(Money other) => paisa >= other.paisa;

  /// `"1350.00"` — the wire format.
  String toApiString() {
    final neg = paisa < 0;
    final abs = paisa.abs();
    final frac = (abs % 100).toString().padLeft(2, '0');
    return '${neg ? '-' : ''}${abs ~/ 100}.$frac';
  }

  /// `"৳ 1,350.00"` — for the screen.
  String format() {
    final neg = paisa < 0;
    final abs = paisa.abs();
    final whole = (abs ~/ 100).toString();
    final frac = (abs % 100).toString().padLeft(2, '0');
    final buf = StringBuffer();
    for (var i = 0; i < whole.length; i++) {
      if (i > 0 && (whole.length - i) % 3 == 0) buf.write(',');
      buf.write(whole[i]);
    }
    return '${neg ? '-' : ''}৳ $buf.$frac';
  }

  @override
  int compareTo(Money other) => paisa.compareTo(other.paisa);

  @override
  bool operator ==(Object other) => other is Money && other.paisa == paisa;

  @override
  int get hashCode => paisa.hashCode;

  @override
  String toString() => toApiString();
}
