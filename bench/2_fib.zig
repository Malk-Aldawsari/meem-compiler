const std = @import("std");

fn fib(n: i64) i64 {
    return if (n < 2) n else fib(n - 1) + fib(n - 2);
}

pub fn main() !void {
    var n: i64 = 40;
    const volatile_n: *volatile i64 = &n;
    const stdout = std.io.getStdOut().writer();
    try stdout.print("{d}\n", .{fib(volatile_n.*)});
}
