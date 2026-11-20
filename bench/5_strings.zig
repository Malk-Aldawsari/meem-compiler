const std = @import("std");

fn utf8Len(s: []const u8) usize {
    var n: usize = 0;
    for (s) |c| if ((c & 0xC0) != 0x80) {
        n += 1;
    };
    return n;
}

pub fn main() !void {
    var gpa = std.heap.GeneralPurposeAllocator(.{}){};
    defer _ = gpa.deinit();
    const allocator = gpa.allocator();
    var text = std.ArrayList(u8).init(allocator);
    defer text.deinit();
    try text.append('0');
    var piece: [64]u8 = undefined;
    var i: i64 = 0;
    while (i < 400000) : (i += 1) {
        const written = try std.fmt.bufPrint(&piece, "كلمة{d} ", .{@rem(i, 1000)});
        try text.appendSlice(written);
    }
    const stdout = std.io.getStdOut().writer();
    try stdout.print("{d}\n", .{utf8Len(text.items)});

    var count: i64 = 0;
    const needle = "كلمة77 ";
    var round: i64 = 0;
    while (round < 20) : (round += 1) {
        var from: usize = 0;
        while (std.mem.indexOfPos(u8, text.items, from, needle)) |at| {
            count += 1;
            from = at + needle.len;
        }
    }
    try stdout.print("{d}\n", .{count});

    const old = "كلمة5";
    const new_ = "ك";
    var out = std.ArrayList(u8).init(allocator);
    defer out.deinit();
    var from: usize = 0;
    while (std.mem.indexOfPos(u8, text.items, from, old)) |at| {
        try out.appendSlice(text.items[from..at]);
        try out.appendSlice(new_);
        from = at + old.len;
    }
    try out.appendSlice(text.items[from..]);
    try stdout.print("{d}\n", .{utf8Len(out.items)});
}
