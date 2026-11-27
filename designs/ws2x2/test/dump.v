// Second Icarus root (-s dump): writes a VCD of the whole design for Die Studio's Waves view.
module dump;
  initial begin
    $dumpfile("ws2x2.vcd");
    $dumpvars(0, ws2x2);
  end
endmodule
