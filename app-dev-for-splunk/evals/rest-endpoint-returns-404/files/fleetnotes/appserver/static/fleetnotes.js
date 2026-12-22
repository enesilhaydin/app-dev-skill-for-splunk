require(["jquery", "splunkjs/mvc", "splunkjs/mvc/simplexml/ready!"], function ($, mvc) {
    var service = mvc.createService();
    var endpoint = "/servicesNS/nobody/fleetnotes/fleetnotes/notes";

    function render(notes) {
        var list = $("#fleetnotes-list").empty();
        notes.forEach(function (item) {
            $("<li>").text(item.vehicle + ": " + item.note + " (" + item.author + ")").appendTo(list);
        });
    }

    function load() {
        service.get(endpoint, {}, function (err, response) {
            if (err) {
                $("#fleetnotes-error").text("Could not load notes (HTTP " + err.status + ")");
                return;
            }
            render(response.data.notes || []);
        });
    }

    $("#fleetnotes-add").on("click", function () {
        var body = JSON.stringify({ vehicle: $("#fleetnotes-vehicle").val(), note: $("#fleetnotes-note").val() });
        service.request(endpoint, "POST", null, null, body, { "Content-Type": "application/json" }, function (err) {
            if (err) {
                $("#fleetnotes-error").text("Could not save the note (HTTP " + err.status + ")");
                return;
            }
            load();
        });
    });

    load();
});
